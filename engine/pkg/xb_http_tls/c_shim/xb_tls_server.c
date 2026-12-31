/* SPDX-License-Identifier: MIT
 *
 * xb_tls_server.c — OpenSSL 3 memory-BIO TLS server shim for the MC 26.4.1
 * JSON-RPC Management Server (`wss://`).  No OS sockets are touched here.
 *
 * Security invariants:
 *   - TLS 1.2 minimum.
 *   - PKCS#12 (.p12/.pfx) keystores matching Java ManagementServer
 *     KeyStore.getInstance("PKCS12"), plus PEM cert-chain + key fallback.
 *   - Private key must match leaf certificate.
 *   - Fixed-size mutex/SRWLOCK-guarded, generation-tagged handle tables;
 *     raw C pointers are never exposed as handles.
 *   - Passwords are cleansed with OPENSSL_cleanse and never logged.
 *   - Bounded memory-BIO pending input (1 MiB).
 */

#ifndef _CRT_SECURE_NO_WARNINGS
#define _CRT_SECURE_NO_WARNINGS
#endif
#ifdef _WIN32
#ifndef _WIN32_WINNT
#define _WIN32_WINNT 0x0601
#endif
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#else
#include <pthread.h>
#endif

#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define OPENSSL_API_COMPAT 0x30000000L
#include <openssl/bio.h>
#include <openssl/crypto.h>
#include <openssl/err.h>
#include <openssl/evp.h>
#include <openssl/pem.h>
#include <openssl/pkcs12.h>
#include <openssl/rsa.h>
#include <openssl/ssl.h>
#include <openssl/x509.h>
#include <openssl/x509v3.h>

/* ------------------------------------------------------------------------- */
/* Platform mutex                                                            */
/* ------------------------------------------------------------------------- */

#ifdef _WIN32
typedef SRWLOCK xb_tls_mutex_t;
#define XB_TLS_MUTEX_INIT SRWLOCK_INIT
static void xb_tls_mutex_lock(xb_tls_mutex_t *m) { AcquireSRWLockExclusive(m); }
static void xb_tls_mutex_unlock(xb_tls_mutex_t *m) { ReleaseSRWLockExclusive(m); }
#else
typedef pthread_mutex_t xb_tls_mutex_t;
#define XB_TLS_MUTEX_INIT PTHREAD_MUTEX_INITIALIZER
static void xb_tls_mutex_lock(xb_tls_mutex_t *m) { (void)pthread_mutex_lock(m); }
static void xb_tls_mutex_unlock(xb_tls_mutex_t *m) { (void)pthread_mutex_unlock(m); }
#endif

/* ------------------------------------------------------------------------- */
/* Constants and generation-tagged handle tables                             */
/* ------------------------------------------------------------------------- */

#define XB_TLS_MAX_CTXS        64u
#define XB_TLS_MAX_CONNS       1024u
#define XB_TLS_MAX_TEST_CLIENTS 16u
#define XB_TLS_MAX_PASSWORD    4096u
#define XB_TLS_MAX_PATH        4096u
#define XB_TLS_MAX_RBIO_PENDING (1024u * 1024u)
#define XB_TLS_MAX_KEYSTORE_BYTES (16u * 1024u * 1024u)
#define XB_TLS_MAX_CHAIN_CERTS 32u
#define XB_TLS_TEST_HANDLE_TAG (UINT64_C(0x8000000000000000))

typedef struct {
    SSL_CTX *ctx;
    uint32_t gen;
    uint8_t used;
} XbTlsCtxSlot;

typedef struct {
    SSL *ssl;
    BIO *rbio;
    BIO *wbio;
    uint32_t gen;
    uint8_t used;
    uint8_t is_server;
    uint8_t shutdown_started;
} XbTlsConnSlot;

static xb_tls_mutex_t g_tls_ctx_mu = XB_TLS_MUTEX_INIT;
static XbTlsCtxSlot g_tls_ctx_slots[XB_TLS_MAX_CTXS];
static uint32_t g_tls_ctx_gen = 0u;

static xb_tls_mutex_t g_tls_conn_mu = XB_TLS_MUTEX_INIT;
static XbTlsConnSlot g_tls_conn_slots[XB_TLS_MAX_CONNS];
static uint32_t g_tls_conn_gen = 0u;
static XbTlsConnSlot g_tls_test_client_slots[XB_TLS_MAX_TEST_CLIENTS];
static uint32_t g_tls_test_client_gen = 0u;

static uint32_t xb_tls_next_gen(uint32_t *counter) {
    uint32_t g = ++(*counter);
    if (g == 0u) {
        g = ++(*counter);
        if (g == 0u) {
            g = 1u;
        }
    }
    return g;
}

static uint32_t xb_tls_next_test_gen(uint32_t *counter) {
    uint32_t g = xb_tls_next_gen(counter) & 0x7fffffffu;
    if (g == 0u) {
        g = xb_tls_next_gen(counter) & 0x7fffffffu;
        if (g == 0u) {
            g = 1u;
        }
    }
    return g;
}

static uint64_t xb_tls_make_handle(uint32_t gen, size_t idx, int is_test) {
    uint64_t h = ((uint64_t)gen << 32) | (uint64_t)(idx + 1u);
    if (is_test) {
        h |= XB_TLS_TEST_HANDLE_TAG;
    }
    return h;
}

static int xb_tls_parse_handle(uint64_t handle, size_t *idx_out,
                               uint32_t *gen_out, int *is_test_out) {
    if (handle == 0u) {
        return 0;
    }
    int is_test = (handle & XB_TLS_TEST_HANDLE_TAG) != 0u;
    uint64_t raw = is_test ? (handle & ~XB_TLS_TEST_HANDLE_TAG) : handle;
    uint64_t low = raw & 0xffffffffu;
    uint32_t gen = (uint32_t)(raw >> 32);
    if (low == 0u || gen == 0u) {
        return 0;
    }
    *idx_out = (size_t)(low - 1u);
    *gen_out = gen;
    if (is_test_out) {
        *is_test_out = is_test;
    }
    return 1;
}

static XbTlsCtxSlot *xb_tls_ctx_lookup_locked(uint64_t handle) {
    size_t idx = 0u;
    uint32_t gen = 0u;
    int is_test = 0;
    if (!xb_tls_parse_handle(handle, &idx, &gen, &is_test) || is_test ||
        idx >= XB_TLS_MAX_CTXS) {
        return NULL;
    }
    XbTlsCtxSlot *slot = &g_tls_ctx_slots[idx];
    if (!slot->used || slot->gen != gen || slot->ctx == NULL) {
        return NULL;
    }
    return slot;
}

static XbTlsConnSlot *xb_tls_conn_lookup_locked(uint64_t handle) {
    size_t idx = 0u;
    uint32_t gen = 0u;
    int is_test = 0;
    if (!xb_tls_parse_handle(handle, &idx, &gen, &is_test)) {
        return NULL;
    }
    XbTlsConnSlot *slot = NULL;
    if (is_test) {
        if (idx >= XB_TLS_MAX_TEST_CLIENTS) {
            return NULL;
        }
        slot = &g_tls_test_client_slots[idx];
    } else {
        if (idx >= XB_TLS_MAX_CONNS) {
            return NULL;
        }
        slot = &g_tls_conn_slots[idx];
    }
    if (!slot->used || slot->gen != gen || slot->ssl == NULL) {
        return NULL;
    }
    return slot;
}

static uint64_t xb_tls_ctx_add(SSL_CTX *ctx) {
    if (!ctx) {
        return 0u;
    }
    uint64_t out = 0u;
    xb_tls_mutex_lock(&g_tls_ctx_mu);
    for (size_t i = 0u; i < XB_TLS_MAX_CTXS; i++) {
        if (!g_tls_ctx_slots[i].used) {
            uint32_t g = xb_tls_next_gen(&g_tls_ctx_gen);
            g_tls_ctx_slots[i].ctx = ctx;
            g_tls_ctx_slots[i].gen = g;
            g_tls_ctx_slots[i].used = 1u;
            out = xb_tls_make_handle(g, i, 0);
            break;
        }
    }
    xb_tls_mutex_unlock(&g_tls_ctx_mu);
    return out;
}

static uint64_t xb_tls_conn_add(SSL *ssl, BIO *rbio, BIO *wbio,
                                int is_server, int is_test) {
    if (!ssl || !rbio || !wbio) {
        return 0u;
    }
    uint64_t out = 0u;
    xb_tls_mutex_lock(&g_tls_conn_mu);
    if (is_test) {
        for (size_t i = 0u; i < XB_TLS_MAX_TEST_CLIENTS; i++) {
            if (!g_tls_test_client_slots[i].used) {
                uint32_t g = xb_tls_next_test_gen(&g_tls_test_client_gen);
                g_tls_test_client_slots[i].ssl = ssl;
                g_tls_test_client_slots[i].rbio = rbio;
                g_tls_test_client_slots[i].wbio = wbio;
                g_tls_test_client_slots[i].gen = g;
                g_tls_test_client_slots[i].used = 1u;
                g_tls_test_client_slots[i].is_server = is_server ? 1u : 0u;
                g_tls_test_client_slots[i].shutdown_started = 0u;
                out = xb_tls_make_handle(g, i, 1);
                break;
            }
        }
    } else {
        for (size_t i = 0u; i < XB_TLS_MAX_CONNS; i++) {
            if (!g_tls_conn_slots[i].used) {
                uint32_t g = xb_tls_next_gen(&g_tls_conn_gen);
                g_tls_conn_slots[i].ssl = ssl;
                g_tls_conn_slots[i].rbio = rbio;
                g_tls_conn_slots[i].wbio = wbio;
                g_tls_conn_slots[i].gen = g;
                g_tls_conn_slots[i].used = 1u;
                g_tls_conn_slots[i].is_server = is_server ? 1u : 0u;
                g_tls_conn_slots[i].shutdown_started = 0u;
                out = xb_tls_make_handle(g, i, 0);
                break;
            }
        }
    }
    xb_tls_mutex_unlock(&g_tls_conn_mu);
    return out;
}

/* ------------------------------------------------------------------------- */
/* File/password helpers                                                     */
/* ------------------------------------------------------------------------- */

static int xb_tls_copy_cstr(const uint8_t *bytes, size_t len, size_t max_len,
                            char **out) {
    if (!out) {
        return 0;
    }
    *out = NULL;
    if (len > max_len) {
        return 0;
    }
    if (len > 0u && bytes == NULL) {
        return 0;
    }
    if (len > 0u && memchr(bytes, 0, len) != NULL) {
        return 0;
    }
    char *p = (char *)malloc(len + 1u);
    if (!p) {
        return 0;
    }
    if (len > 0u) {
        memcpy(p, bytes, len);
    }
    p[len] = '\0';
    *out = p;
    return 1;
}

static void xb_tls_clean_free(char *p, size_t len) {
    if (p) {
        OPENSSL_cleanse(p, len + 1u);
        free(p);
    }
}

static void xb_tls_clean_bytes_free(uint8_t *buf, size_t len, size_t cap) {
    if (buf) {
        if (cap > 0u) {
            OPENSSL_cleanse(buf, cap);
        } else if (len > 0u) {
            OPENSSL_cleanse(buf, len);
        }
        free(buf);
    }
}

static int xb_tls_read_file_bounded(const char *utf8_path,
                                    uint8_t **out_buf, size_t *out_len) {
    if (!utf8_path || !out_buf || !out_len) {
        return 0;
    }
    *out_buf = NULL;
    *out_len = 0u;
    FILE *fp = NULL;
#ifdef _WIN32
    int wlen = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS,
                                   utf8_path, -1, NULL, 0);
    if (wlen <= 0) {
        return 0;
    }
    wchar_t *wpath = (wchar_t *)malloc((size_t)wlen * sizeof(wchar_t));
    if (!wpath) {
        return 0;
    }
    if (MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS,
                            utf8_path, -1, wpath, wlen) != wlen) {
        free(wpath);
        return 0;
    }
    fp = _wfopen(wpath, L"rb");
    free(wpath);
#else
    fp = fopen(utf8_path, "rb");
#endif
    if (!fp) {
        return 0;
    }
    size_t cap = 4096u;
    size_t len = 0u;
    uint8_t *buf = (uint8_t *)malloc(cap);
    if (!buf) {
        fclose(fp);
        return 0;
    }
    int ok = 1;
    while (ok) {
        if (len == cap) {
            size_t next = cap * 2u;
            if (next > XB_TLS_MAX_KEYSTORE_BYTES + 1u) {
                next = XB_TLS_MAX_KEYSTORE_BYTES + 1u;
            }
            if (next <= cap) {
                ok = 0;
                break;
            }
            uint8_t *grown = (uint8_t *)realloc(buf, next);
            if (!grown) {
                ok = 0;
                break;
            }
            buf = grown;
            cap = next;
        }
        size_t want = cap - len;
        if (want > 65536u) {
            want = 65536u;
        }
        size_t n = fread(buf + len, 1u, want, fp);
        if (n > 0u) {
            if (n > XB_TLS_MAX_KEYSTORE_BYTES - len) {
                len += n;
                ok = 0;
                break;
            }
            len += n;
        }
        if (n < want) {
            if (ferror(fp)) {
                ok = 0;
            }
            break;
        }
    }
    fclose(fp);
    if (!ok) {
        xb_tls_clean_bytes_free(buf, len, cap);
        return 0;
    }
    *out_buf = buf;
    *out_len = len;
    return 1;
}

typedef struct {
    const char *data;
    size_t len;
} XbTlsPass;

static int xb_tls_pem_pass_cb(char *buf, int size, int rwflag, void *u) {
    (void)rwflag;
    const XbTlsPass *p = (const XbTlsPass *)u;
    if (!buf || !p || size <= 0) {
        return 0;
    }
    if (p->len > (size_t)size) {
        return 0;
    }
    if (p->len > 0u) {
        if (!p->data) {
            return 0;
        }
        memcpy(buf, p->data, p->len);
    }
    if (p->len < (size_t)size) {
        buf[p->len] = '\0';
    }
    return (int)p->len;
}

/* Returns -1 when the buffer is not PKCS#12 DER (d2i returned NULL),
 * 0 on parse failure, and 1 on success. */
static int xb_tls_parse_pkcs12_mem(const uint8_t *data, size_t len,
                                   const char *pass,
                                   EVP_PKEY **out_pkey, X509 **out_cert,
                                   STACK_OF(X509) **out_ca) {
    *out_pkey = NULL;
    *out_cert = NULL;
    *out_ca = NULL;
    if (!data || len == 0u || len > (size_t)INT_MAX) {
        return -1;
    }
    ERR_clear_error();
    BIO *bio = BIO_new_mem_buf((const void *)data, (int)len);
    if (!bio) {
        ERR_clear_error();
        return 0;
    }
    PKCS12 *p12 = d2i_PKCS12_bio(bio, NULL);
    BIO_free(bio);
    if (!p12) {
        ERR_clear_error();
        return -1;
    }
    EVP_PKEY *pkey = NULL;
    X509 *cert = NULL;
    STACK_OF(X509) *ca = NULL;
    int ok = 0;
    if (PKCS12_parse(p12, pass, &pkey, &cert, &ca) == 1 && cert) {
        *out_pkey = pkey;
        *out_cert = cert;
        *out_ca = ca;
        ok = 1;
    } else {
        if (ca) {
            sk_X509_pop_free(ca, X509_free);
        }
        X509_free(cert);
        EVP_PKEY_free(pkey);
        ERR_clear_error();
    }
    PKCS12_free(p12);
    return ok;
}

static int xb_tls_load_pkcs12_ctx(SSL_CTX *ctx, const uint8_t *data, size_t len,
                                  const char *pass) {
    EVP_PKEY *pkey = NULL;
    X509 *cert = NULL;
    STACK_OF(X509) *ca = NULL;
    int st = xb_tls_parse_pkcs12_mem(data, len, pass, &pkey, &cert, &ca);
    if (st != 1) {
        return st;
    }
    if (!pkey || !cert) {
        if (ca) {
            sk_X509_pop_free(ca, X509_free);
        }
        X509_free(cert);
        EVP_PKEY_free(pkey);
        ERR_clear_error();
        return 0;
    }
    int ok = 0;
    if (SSL_CTX_use_certificate(ctx, cert) != 1) {
        goto done;
    }
    if (SSL_CTX_use_PrivateKey(ctx, pkey) != 1) {
        goto done;
    }
    if (ca) {
        while (sk_X509_num(ca) > 0) {
            X509 *chain = sk_X509_shift(ca);
            if (!chain) {
                goto done;
            }
            if (SSL_CTX_add_extra_chain_cert(ctx, chain) != 1) {
                X509_free(chain);
                goto done;
            }
        }
    }
    if (SSL_CTX_check_private_key(ctx) != 1 || SSL_CTX_get0_certificate(ctx) == NULL) {
        goto done;
    }
    ok = 1;

done:
    if (ca) {
        sk_X509_pop_free(ca, X509_free);
    }
    X509_free(cert);
    EVP_PKEY_free(pkey);
    if (!ok) {
        ERR_clear_error();
    }
    return ok;
}

static int xb_tls_load_pem_ctx(SSL_CTX *ctx, const uint8_t *data, size_t len,
                               const char *pass, size_t pass_len) {
    if (!data || len == 0u || len > (size_t)INT_MAX) {
        return 0;
    }
    ERR_clear_error();
    XbTlsPass p = { pass, pass_len };
    BIO *cert_bio = BIO_new_mem_buf((const void *)data, (int)len);
    if (!cert_bio) {
        ERR_clear_error();
        return 0;
    }
    X509 *leaf = PEM_read_bio_X509(cert_bio, NULL, xb_tls_pem_pass_cb, &p);
    if (!leaf) {
        BIO_free(cert_bio);
        ERR_clear_error();
        return 0;
    }
    STACK_OF(X509) *chain = sk_X509_new_null();
    int chain_ok = chain != NULL;
    if (chain_ok) {
        for (size_t i = 0u; i < XB_TLS_MAX_CHAIN_CERTS; i++) {
            X509 *extra = PEM_read_bio_X509(cert_bio, NULL, xb_tls_pem_pass_cb, &p);
            if (!extra) {
                ERR_clear_error();
                break;
            }
            if (!sk_X509_push(chain, extra)) {
                X509_free(extra);
                chain_ok = 0;
                break;
            }
        }
    }
    BIO_free(cert_bio);
    BIO *key_bio = BIO_new_mem_buf((const void *)data, (int)len);
    EVP_PKEY *pkey = NULL;
    if (key_bio) {
        pkey = PEM_read_bio_PrivateKey(key_bio, NULL, xb_tls_pem_pass_cb, &p);
        BIO_free(key_bio);
    }
    int ok = chain_ok && pkey != NULL;
    if (ok) {
        if (SSL_CTX_use_certificate(ctx, leaf) != 1) {
            ok = 0;
        } else if (SSL_CTX_use_PrivateKey(ctx, pkey) != 1) {
            ok = 0;
        } else {
            while (sk_X509_num(chain) > 0) {
                X509 *c = sk_X509_shift(chain);
                if (!c) {
                    ok = 0;
                    break;
                }
                if (SSL_CTX_add_extra_chain_cert(ctx, c) != 1) {
                    X509_free(c);
                    ok = 0;
                    break;
                }
            }
            if (ok && (SSL_CTX_check_private_key(ctx) != 1 ||
                       SSL_CTX_get0_certificate(ctx) == NULL)) {
                ok = 0;
            }
        }
    }
    if (chain) {
        sk_X509_pop_free(chain, X509_free);
    }
    EVP_PKEY_free(pkey);
    X509_free(leaf);
    if (!ok) {
        ERR_clear_error();
    }
    return ok ? 1 : 0;
}

/* ------------------------------------------------------------------------- */
/* Server SSL_CTX API                                                        */
/* ------------------------------------------------------------------------- */

uint64_t xb_tls_server_ctx_new(const uint8_t *path_bytes, size_t path_len,
                               const uint8_t *pass_bytes, size_t pass_len) {
    if (!path_bytes || path_len == 0u || path_len > XB_TLS_MAX_PATH ||
        pass_len > XB_TLS_MAX_PASSWORD) {
        return 0u;
    }
    if (pass_len > 0u && !pass_bytes) {
        return 0u;
    }
    char *path = NULL;
    char *pass = NULL;
    if (!xb_tls_copy_cstr(path_bytes, path_len, XB_TLS_MAX_PATH, &path)) {
        return 0u;
    }
    if (!xb_tls_copy_cstr(pass_bytes, pass_len, XB_TLS_MAX_PASSWORD, &pass)) {
        free(path);
        return 0u;
    }
    uint8_t *file_data = NULL;
    size_t file_len = 0u;
    int have_file = xb_tls_read_file_bounded(path, &file_data, &file_len);
    uint64_t handle = 0u;
    SSL_CTX *ctx = have_file ? SSL_CTX_new(TLS_server_method()) : NULL;
    if (ctx) {
        if (SSL_CTX_set_min_proto_version(ctx, TLS1_2_VERSION) == 1) {
            (void)SSL_CTX_set_options(ctx, SSL_OP_NO_COMPRESSION |
                                            SSL_OP_CIPHER_SERVER_PREFERENCE |
                                            SSL_OP_NO_RENEGOTIATION);
            int st = xb_tls_load_pkcs12_ctx(ctx, file_data, file_len, pass);
            if (st < 0) {
                st = xb_tls_load_pem_ctx(ctx, file_data, file_len, pass, pass_len);
            }
            if (st == 1) {
                handle = xb_tls_ctx_add(ctx);
            }
        }
        if (handle == 0u) {
            SSL_CTX_free(ctx);
        }
    }
    xb_tls_clean_bytes_free(file_data, file_len, 0u);
    xb_tls_clean_free(pass, pass_len);
    free(path);
    ERR_clear_error();
    return handle;
}

int32_t xb_tls_server_ctx_free(uint64_t ctx_handle) {
    SSL_CTX *ctx = NULL;
    xb_tls_mutex_lock(&g_tls_ctx_mu);
    XbTlsCtxSlot *slot = xb_tls_ctx_lookup_locked(ctx_handle);
    if (slot) {
        ctx = slot->ctx;
        slot->ctx = NULL;
        slot->used = 0u;
    }
    xb_tls_mutex_unlock(&g_tls_ctx_mu);
    if (!ctx) {
        return -1;
    }
    SSL_CTX_free(ctx);
    return 0;
}

/* ------------------------------------------------------------------------- */
/* Memory-BIO connection API                                                 */
/* ------------------------------------------------------------------------- */

static uint64_t xb_tls_conn_create(SSL_CTX *ctx, int is_server,
                                   const char *verify_host, int is_test) {
    if (!ctx) {
        return 0u;
    }
    ERR_clear_error();
    SSL *ssl = SSL_new(ctx);
    if (!ssl) {
        ERR_clear_error();
        return 0u;
    }
    BIO *rbio = BIO_new(BIO_s_mem());
    BIO *wbio = BIO_new(BIO_s_mem());
    if (!rbio || !wbio) {
        BIO_free(rbio);
        BIO_free(wbio);
        SSL_free(ssl);
        ERR_clear_error();
        return 0u;
    }
    /* An empty read BIO must look like WANT_READ, not EOF. */
    (void)BIO_set_mem_eof_return(rbio, -1);
    SSL_set_bio(ssl, rbio, wbio);
    if (is_server) {
        SSL_set_accept_state(ssl);
    } else {
        SSL_set_connect_state(ssl);
    }
    (void)SSL_set_mode(ssl, SSL_MODE_ENABLE_PARTIAL_WRITE |
                            SSL_MODE_ACCEPT_MOVING_WRITE_BUFFER);
    if (verify_host) {
        if (SSL_set_tlsext_host_name(ssl, verify_host) != 1 ||
            SSL_set1_host(ssl, verify_host) != 1) {
            SSL_free(ssl);
            ERR_clear_error();
            return 0u;
        }
    }
    uint64_t handle = xb_tls_conn_add(ssl, rbio, wbio, is_server, is_test);
    if (handle == 0u) {
        SSL_free(ssl);
    }
    return handle;
}

uint64_t xb_tls_conn_new(uint64_t ctx_handle) {
    uint64_t handle = 0u;
    xb_tls_mutex_lock(&g_tls_ctx_mu);
    XbTlsCtxSlot *slot = xb_tls_ctx_lookup_locked(ctx_handle);
    if (slot && slot->ctx) {
        /* SSL_new increments the SSL_CTX reference count, so freeing the
         * context handle later cannot invalidate live connections. */
        handle = xb_tls_conn_create(slot->ctx, 1, NULL, 0);
    }
    xb_tls_mutex_unlock(&g_tls_ctx_mu);
    return handle;
}

int32_t xb_tls_conn_free(uint64_t conn_handle) {
    SSL *ssl = NULL;
    xb_tls_mutex_lock(&g_tls_conn_mu);
    XbTlsConnSlot *slot = xb_tls_conn_lookup_locked(conn_handle);
    if (slot) {
        ssl = slot->ssl;
        slot->ssl = NULL;
        slot->rbio = NULL;
        slot->wbio = NULL;
        slot->used = 0u;
        slot->shutdown_started = 0u;
    }
    xb_tls_mutex_unlock(&g_tls_conn_mu);
    if (!ssl) {
        return -1;
    }
    SSL_free(ssl);
    return 0;
}

int32_t xb_tls_conn_feed_net(uint64_t conn_handle, const uint8_t *data, size_t len) {
    if (len > 0u && !data) {
        return -1;
    }
    if (len > (size_t)INT_MAX) {
        return -1;
    }
    xb_tls_mutex_lock(&g_tls_conn_mu);
    XbTlsConnSlot *slot = xb_tls_conn_lookup_locked(conn_handle);
    if (!slot) {
        xb_tls_mutex_unlock(&g_tls_conn_mu);
        return -1;
    }
    size_t pending = BIO_ctrl_pending(slot->rbio);
    if (pending > XB_TLS_MAX_RBIO_PENDING ||
        len > XB_TLS_MAX_RBIO_PENDING - pending) {
        xb_tls_mutex_unlock(&g_tls_conn_mu);
        return -1;
    }
    if (len > 0u) {
        int n = BIO_write(slot->rbio, data, (int)len);
        if (n != (int)len) {
            xb_tls_mutex_unlock(&g_tls_conn_mu);
            return -1;
        }
    }
    xb_tls_mutex_unlock(&g_tls_conn_mu);
    return 0;
}

int64_t xb_tls_conn_drain_net(uint64_t conn_handle, uint8_t *out, size_t cap) {
    if (cap > 0u && !out) {
        return -1;
    }
    xb_tls_mutex_lock(&g_tls_conn_mu);
    XbTlsConnSlot *slot = xb_tls_conn_lookup_locked(conn_handle);
    if (!slot) {
        xb_tls_mutex_unlock(&g_tls_conn_mu);
        return -1;
    }
    if (cap == 0u) {
        xb_tls_mutex_unlock(&g_tls_conn_mu);
        return 0;
    }
    size_t pending = BIO_ctrl_pending(slot->wbio);
    if (pending == 0u) {
        xb_tls_mutex_unlock(&g_tls_conn_mu);
        return 0;
    }
    size_t want = cap < pending ? cap : pending;
    if (want > (size_t)INT_MAX) {
        want = (size_t)INT_MAX;
    }
    int n = BIO_read(slot->wbio, out, (int)want);
    xb_tls_mutex_unlock(&g_tls_conn_mu);
    if (n <= 0) {
        return -1;
    }
    return (int64_t)n;
}

int64_t xb_tls_conn_read_app(uint64_t conn_handle, uint8_t *out, size_t cap) {
    if (cap > 0u && !out) {
        return -2;
    }
    if (cap == 0u) {
        return 0;
    }
    if (cap > (size_t)INT_MAX) {
        cap = (size_t)INT_MAX;
    }
    xb_tls_mutex_lock(&g_tls_conn_mu);
    XbTlsConnSlot *slot = xb_tls_conn_lookup_locked(conn_handle);
    if (!slot) {
        xb_tls_mutex_unlock(&g_tls_conn_mu);
        return -2;
    }
    SSL *ssl = slot->ssl;
    if (!SSL_is_init_finished(ssl)) {
        ERR_clear_error();
        int hs = slot->is_server ? SSL_accept(ssl) : SSL_connect(ssl);
        if (hs <= 0) {
            int e = SSL_get_error(ssl, hs);
            int64_t ret;
            if (e == SSL_ERROR_WANT_READ || e == SSL_ERROR_WANT_WRITE) {
                ret = 0;
            } else if (e == SSL_ERROR_ZERO_RETURN) {
                ret = -1;
            } else {
                ret = -2;
            }
            xb_tls_mutex_unlock(&g_tls_conn_mu);
            return ret;
        }
    }
    ERR_clear_error();
    int n = SSL_read(ssl, out, (int)cap);
    if (n > 0) {
        xb_tls_mutex_unlock(&g_tls_conn_mu);
        return (int64_t)n;
    }
    int e = SSL_get_error(ssl, n);
    int64_t ret;
    if (e == SSL_ERROR_WANT_READ || e == SSL_ERROR_WANT_WRITE) {
        ret = 0;
    } else if (e == SSL_ERROR_ZERO_RETURN) {
        ret = -1;
    } else {
        ret = -2;
    }
    xb_tls_mutex_unlock(&g_tls_conn_mu);
    return ret;
}

int64_t xb_tls_conn_write_app(uint64_t conn_handle, const uint8_t *data, size_t len) {
    if (len > 0u && !data) {
        return -1;
    }
    if (len == 0u) {
        return 0;
    }
    size_t want = len > (size_t)INT_MAX ? (size_t)INT_MAX : len;
    xb_tls_mutex_lock(&g_tls_conn_mu);
    XbTlsConnSlot *slot = xb_tls_conn_lookup_locked(conn_handle);
    if (!slot) {
        xb_tls_mutex_unlock(&g_tls_conn_mu);
        return -1;
    }
    ERR_clear_error();
    int n = SSL_write(slot->ssl, data, (int)want);
    int64_t ret;
    if (n > 0) {
        ret = (int64_t)n;
    } else {
        int e = SSL_get_error(slot->ssl, n);
        if (e == SSL_ERROR_WANT_READ || e == SSL_ERROR_WANT_WRITE) {
            ret = 0;
        } else {
            ret = -1;
        }
    }
    xb_tls_mutex_unlock(&g_tls_conn_mu);
    return ret;
}

int32_t xb_tls_conn_shutdown(uint64_t conn_handle) {
    xb_tls_mutex_lock(&g_tls_conn_mu);
    XbTlsConnSlot *slot = xb_tls_conn_lookup_locked(conn_handle);
    if (!slot) {
        xb_tls_mutex_unlock(&g_tls_conn_mu);
        return -1;
    }
    if (slot->shutdown_started) {
        xb_tls_mutex_unlock(&g_tls_conn_mu);
        return 0;
    }
    slot->shutdown_started = 1u;
    ERR_clear_error();
    int r = SSL_shutdown(slot->ssl);
    int32_t ret = 0;
    if (r < 0) {
        int e = SSL_get_error(slot->ssl, r);
        if (e != SSL_ERROR_WANT_READ && e != SSL_ERROR_WANT_WRITE) {
            ret = -1;
        }
    }
    xb_tls_mutex_unlock(&g_tls_conn_mu);
    return ret;
}

int32_t xb_tls_conn_is_ready(uint64_t conn_handle) {
    xb_tls_mutex_lock(&g_tls_conn_mu);
    XbTlsConnSlot *slot = xb_tls_conn_lookup_locked(conn_handle);
    int32_t ret = -1;
    if (slot) {
        ret = SSL_is_init_finished(slot->ssl) ? 1 : 0;
    }
    xb_tls_mutex_unlock(&g_tls_conn_mu);
    return ret;
}

/* ------------------------------------------------------------------------- */
/* Self-contained test PKI + client helpers (never used by production wiring)*/
/* ------------------------------------------------------------------------- */

static int xb_tls_make_self_signed(EVP_PKEY **out_key, X509 **out_cert) {
    if (!out_key || !out_cert) {
        return 0;
    }
    *out_key = NULL;
    *out_cert = NULL;
    ERR_clear_error();
    EVP_PKEY *pkey = EVP_RSA_gen(2048u);
    if (!pkey) {
        ERR_clear_error();
        return 0;
    }
    X509 *x = X509_new();
    if (!x) {
        EVP_PKEY_free(pkey);
        ERR_clear_error();
        return 0;
    }
    int ok = 0;
    if (X509_set_version(x, 2L) == 1 &&
        ASN1_INTEGER_set(X509_get_serialNumber(x), 1L) == 1 &&
        X509_gmtime_adj(X509_getm_notBefore(x), -3600L) != NULL &&
        X509_gmtime_adj(X509_getm_notAfter(x), 60L * 60L * 24L * 365L) != NULL &&
        X509_set_pubkey(x, pkey) == 1) {
        X509_NAME *name = X509_get_subject_name(x);
        if (name &&
            X509_NAME_add_entry_by_txt(name, "CN", MBSTRING_ASC,
                                       (const unsigned char *)"localhost",
                                       -1, -1, 0) == 1 &&
            X509_set_issuer_name(x, name) == 1) {
            X509V3_CTX v3;
            X509V3_set_ctx_nodb(&v3);
            X509V3_set_ctx(&v3, x, x, NULL, NULL, 0);
            X509_EXTENSION *ext = X509V3_EXT_conf_nid(
                NULL, &v3, NID_subject_alt_name, "DNS:localhost,IP:127.0.0.1");
            if (ext) {
                int added = X509_add_ext(x, ext, -1) == 1;
                X509_EXTENSION_free(ext);
                if (added && X509_sign(x, pkey, EVP_sha256()) > 0) {
                    ok = 1;
                }
            }
        }
    }
    if (!ok) {
        X509_free(x);
        EVP_PKEY_free(pkey);
        ERR_clear_error();
        return 0;
    }
    *out_key = pkey;
    *out_cert = x;
    return 1;
}

int64_t xb_tls_generate_self_signed_p12_mem(const uint8_t *pass_bytes, size_t pass_len,
                                            uint8_t *out, size_t out_len) {
    if (!out || out_len == 0u || pass_len > XB_TLS_MAX_PASSWORD) {
        return -1;
    }
    if (pass_len > 0u && !pass_bytes) {
        return -1;
    }
    char *pass = NULL;
    if (!xb_tls_copy_cstr(pass_bytes, pass_len, XB_TLS_MAX_PASSWORD, &pass)) {
        return -1;
    }
    int64_t written = -1;
    EVP_PKEY *pkey = NULL;
    X509 *cert = NULL;
    if (xb_tls_make_self_signed(&pkey, &cert)) {
        PKCS12 *p12 = PKCS12_create(pass, "bam-tls-test", pkey, cert, NULL,
                                    0, 0, 0, 0, 0);
        if (p12) {
            BIO *bio = BIO_new(BIO_s_mem());
            if (bio) {
                if (i2d_PKCS12_bio(bio, p12) == 1) {
                    size_t pending = BIO_ctrl_pending(bio);
                    if (pending > 0u && pending <= out_len) {
                        int n = BIO_read(bio, out, (int)pending);
                        if (n == (int)pending) {
                            written = (int64_t)n;
                        }
                    }
                }
            }
            BIO_free(bio);
            PKCS12_free(p12);
        }
    }
    X509_free(cert);
    EVP_PKEY_free(pkey);
    xb_tls_clean_free(pass, pass_len);
    ERR_clear_error();
    return written;
}

int64_t xb_tls_generate_self_signed_pem_mem(const uint8_t *pass_bytes, size_t pass_len,
                                            uint8_t *out, size_t out_len) {
    if (!out || out_len == 0u || pass_len > XB_TLS_MAX_PASSWORD) {
        return -1;
    }
    if (pass_len > 0u && !pass_bytes) {
        return -1;
    }
    char *pass = NULL;
    if (!xb_tls_copy_cstr(pass_bytes, pass_len, XB_TLS_MAX_PASSWORD, &pass)) {
        return -1;
    }
    int64_t written = -1;
    EVP_PKEY *pkey = NULL;
    X509 *cert = NULL;
    BIO *bio = NULL;
    if (xb_tls_make_self_signed(&pkey, &cert)) {
        bio = BIO_new(BIO_s_mem());
        if (bio) {
            int wrote = PEM_write_bio_X509(bio, cert) == 1;
            if (wrote) {
                if (pass_len > 0u) {
                    wrote = PEM_write_bio_PrivateKey(
                        bio, pkey, EVP_aes_256_cbc(),
                        (unsigned char *)pass, (int)pass_len, NULL, NULL) == 1;
                } else {
                    wrote = PEM_write_bio_PrivateKey(
                        bio, pkey, NULL, NULL, 0, NULL, NULL) == 1;
                }
            }
            if (wrote && BIO_flush(bio) == 1) {
                size_t pending = BIO_ctrl_pending(bio);
                if (pending > 0u && pending <= out_len) {
                    int n = BIO_read(bio, out, (int)pending);
                    if (n == (int)pending) {
                        written = (int64_t)n;
                    }
                }
            }
        }
    }
    BIO_free(bio);
    X509_free(cert);
    EVP_PKEY_free(pkey);
    xb_tls_clean_free(pass, pass_len);
    ERR_clear_error();
    return written;
}

static int xb_tls_client_load_trust_p12(SSL_CTX *ctx, const uint8_t *data, size_t len,
                                        const char *pass) {
    EVP_PKEY *pkey = NULL;
    X509 *cert = NULL;
    STACK_OF(X509) *ca = NULL;
    int st = xb_tls_parse_pkcs12_mem(data, len, pass, &pkey, &cert, &ca);
    if (st != 1) {
        return st;
    }
    int ok = 0;
    X509_STORE *store = SSL_CTX_get_cert_store(ctx);
    if (store && X509_STORE_add_cert(store, cert) == 1) {
        ok = 1;
        if (ca) {
            for (int i = 0; i < sk_X509_num(ca); i++) {
                X509 *c = sk_X509_value(ca, i);
                if (c) {
                    (void)X509_STORE_add_cert(store, c);
                }
            }
        }
    }
    if (ca) {
        sk_X509_pop_free(ca, X509_free);
    }
    X509_free(cert);
    EVP_PKEY_free(pkey);
    ERR_clear_error();
    return ok;
}

static int xb_tls_client_load_trust_pem(SSL_CTX *ctx,
                                        const uint8_t *data, size_t len) {
    if (!data || len == 0u || len > (size_t)INT_MAX) {
        return 0;
    }
    ERR_clear_error();
    BIO *bio = BIO_new_mem_buf((const void *)data, (int)len);
    if (!bio) {
        ERR_clear_error();
        return 0;
    }
    X509_STORE *store = SSL_CTX_get_cert_store(ctx);
    int added = 0;
    for (size_t i = 0u; i < XB_TLS_MAX_CHAIN_CERTS; i++) {
        X509 *cert = PEM_read_bio_X509(bio, NULL, NULL, NULL);
        if (!cert) {
            ERR_clear_error();
            break;
        }
        if (store && X509_STORE_add_cert(store, cert) == 1) {
            added = 1;
        }
        X509_free(cert);
    }
    BIO_free(bio);
    ERR_clear_error();
    return added;
}

uint64_t xb_tls_test_client_new(const uint8_t *path_bytes, size_t path_len,
                                const uint8_t *pass_bytes, size_t pass_len) {
    if (!path_bytes || path_len == 0u || path_len > XB_TLS_MAX_PATH ||
        pass_len > XB_TLS_MAX_PASSWORD) {
        return 0u;
    }
    if (pass_len > 0u && !pass_bytes) {
        return 0u;
    }
    char *path = NULL;
    char *pass = NULL;
    if (!xb_tls_copy_cstr(path_bytes, path_len, XB_TLS_MAX_PATH, &path)) {
        return 0u;
    }
    if (!xb_tls_copy_cstr(pass_bytes, pass_len, XB_TLS_MAX_PASSWORD, &pass)) {
        free(path);
        return 0u;
    }
    uint8_t *file_data = NULL;
    size_t file_len = 0u;
    int have_file = xb_tls_read_file_bounded(path, &file_data, &file_len);
    uint64_t handle = 0u;
    SSL_CTX *ctx = have_file ? SSL_CTX_new(TLS_client_method()) : NULL;
    if (ctx) {
        (void)SSL_CTX_set_options(ctx, SSL_OP_NO_RENEGOTIATION);
        int st = xb_tls_client_load_trust_p12(ctx, file_data, file_len, pass);
        int loaded = 0;
        if (st < 0) {
            loaded = xb_tls_client_load_trust_pem(ctx, file_data, file_len);
        } else {
            loaded = st == 1 ? 1 : 0;
        }
        if (loaded == 1 &&
            SSL_CTX_set_min_proto_version(ctx, TLS1_2_VERSION) == 1) {
            SSL_CTX_set_verify(ctx, SSL_VERIFY_PEER, NULL);
            handle = xb_tls_conn_create(ctx, 0, "localhost", 1);
        }
        SSL_CTX_free(ctx);
    }
    xb_tls_clean_bytes_free(file_data, file_len, 0u);
    xb_tls_clean_free(pass, pass_len);
    free(path);
    ERR_clear_error();
    return handle;
}
