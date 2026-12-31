/* Blood & Metal dedicated-session transport. All secrets stay in the
 * OpenSSL boundary. Network requests run on a bounded pair of workers. */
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
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#else
#include <arpa/inet.h>
#include <pthread.h>
#endif
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <openssl/crypto.h>
#include <openssl/evp.h>
#include <openssl/kdf.h>
#include <openssl/rand.h>
#include <openssl/x509.h>

#define BAM_SESSIONS 2048u
#define BAM_WORKERS 2u
#define BAM_QUEUE 32u
#define BAM_PROFILE_MAX 65536u
#define BAM_PUBLIC 44u
#define BAM_NAME_MAX 16u
#define BAM_DIGEST 40u
#define BAM_ADDR_MAX 64u

/* The production verifier accepts only a protocol name and one session digest.
 * It owns the endpoint, TLS policy, timeout and maximum response size. */
extern int bam_check_profile(const char *name, const char *proof, const char *address,
                             uint8_t *out, size_t capacity);

enum stage { UNUSED, SENT_KEY, WAITING, READY, CONFIGURING, REJECTED, UNAVAILABLE };
typedef struct {
    uint64_t token;
    enum stage state;
    EVP_PKEY *ephemeral;
    EVP_CIPHER_CTX *incoming, *outgoing;
    uint8_t hello[8 + BAM_PUBLIC];
    char name[BAM_NAME_MAX + 1];
    char address[BAM_ADDR_MAX];
    uint8_t *profile;
    size_t profile_size;
} Session;

typedef struct {
    uint64_t token;
    char name[BAM_NAME_MAX + 1];
    char address[BAM_ADDR_MAX];
    char proof[BAM_DIGEST + 1];
} Request;

#ifdef _WIN32
typedef SRWLOCK bam_mutex_t;
typedef CONDITION_VARIABLE bam_cond_t;
typedef HANDLE bam_thread_t;
#define BAM_MUTEX_INIT SRWLOCK_INIT
#define BAM_COND_INIT CONDITION_VARIABLE_INIT

static void bam_mutex_lock(bam_mutex_t *m) { AcquireSRWLockExclusive(m); }
static void bam_mutex_unlock(bam_mutex_t *m) { ReleaseSRWLockExclusive(m); }
static void bam_cond_wait(bam_cond_t *c, bam_mutex_t *m) {
    (void)SleepConditionVariableSRW(c, m, INFINITE, 0);
}
static void bam_cond_signal(bam_cond_t *c) { WakeConditionVariable(c); }
static void bam_cond_broadcast(bam_cond_t *c) { WakeAllConditionVariable(c); }
static void bam_thread_join(bam_thread_t *t) {
    if (*t) {
        (void)WaitForSingleObject(*t, INFINITE);
        (void)CloseHandle(*t);
        *t = NULL;
    }
}
static INIT_ONCE g_bam_wsa_once = INIT_ONCE_STATIC_INIT;
static BOOL CALLBACK bam_wsa_init_once(PINIT_ONCE once, PVOID param, PVOID *ctx) {
    (void)once;
    (void)param;
    (void)ctx;
    WSADATA wsa;
    return WSAStartup(MAKEWORD(2, 2), &wsa) == 0 ? TRUE : FALSE;
}
static int bam_net_init(void) {
    return InitOnceExecuteOnce(&g_bam_wsa_once, bam_wsa_init_once, NULL, NULL) ? 1 : 0;
}
#else
typedef pthread_mutex_t bam_mutex_t;
typedef pthread_cond_t bam_cond_t;
typedef pthread_t bam_thread_t;
#define BAM_MUTEX_INIT PTHREAD_MUTEX_INITIALIZER
#define BAM_COND_INIT PTHREAD_COND_INITIALIZER

static void bam_mutex_lock(bam_mutex_t *m) { (void)pthread_mutex_lock(m); }
static void bam_mutex_unlock(bam_mutex_t *m) { (void)pthread_mutex_unlock(m); }
static void bam_cond_wait(bam_cond_t *c, bam_mutex_t *m) {
    (void)pthread_cond_wait(c, m);
}
static void bam_cond_signal(bam_cond_t *c) { (void)pthread_cond_signal(c); }
static void bam_cond_broadcast(bam_cond_t *c) { (void)pthread_cond_broadcast(c); }
static void bam_thread_join(bam_thread_t *t) { (void)pthread_join(*t, NULL); }
static int bam_net_init(void) { return 1; }
#endif

static struct {
    bam_mutex_t mutex;
    bam_cond_t pending;
    bam_thread_t workers[BAM_WORKERS];
    unsigned count, head, queued;
    int exit_hook, stopping;
    uint64_t serial;
    Session sessions[BAM_SESSIONS];
    Request queue[BAM_QUEUE];
} pool = {.mutex = BAM_MUTEX_INIT, .pending = BAM_COND_INIT};

static Session *lookup(uint64_t token) {
    Session *s = &pool.sessions[token % BAM_SESSIONS];
    return token && token == s->token ? s : NULL;
}

static void release_session(Session *s) {
    EVP_PKEY_free(s->ephemeral);
    EVP_CIPHER_CTX_free(s->incoming);
    EVP_CIPHER_CTX_free(s->outgoing);
    if (s->profile) OPENSSL_clear_free(s->profile, BAM_PROFILE_MAX);
    OPENSSL_cleanse(s, sizeof(*s));
}

static void verify_worker_body(void) {
    for (;;) {
        bam_mutex_lock(&pool.mutex);
        while (!pool.stopping && !pool.queued) bam_cond_wait(&pool.pending, &pool.mutex);
        if (pool.stopping) {
            bam_mutex_unlock(&pool.mutex);
            return;
        }
        Request job = pool.queue[pool.head];
        OPENSSL_cleanse(&pool.queue[pool.head], sizeof(job));
        pool.head = (pool.head + 1) % BAM_QUEUE;
        --pool.queued;
        Session *s = lookup(job.token);
        int needed = s && s->state == WAITING;
        bam_mutex_unlock(&pool.mutex);

        /* A completed response must never be delivered to a reused slot. */
        if (needed) {
            uint8_t *body = OPENSSL_malloc(BAM_PROFILE_MAX);
            int n = body ? bam_check_profile(job.name, job.proof, job.address, body, BAM_PROFILE_MAX) : -2;
            bam_mutex_lock(&pool.mutex);
            s = lookup(job.token);
            if (!pool.stopping && s && s->state == WAITING) {
                if (body && n > 0 && n <= (int)BAM_PROFILE_MAX) {
                    s->profile = body;
                    s->profile_size = (size_t)n;
                    s->state = READY;
                    body = NULL;
                } else {
                    s->state = n == -1 ? REJECTED : UNAVAILABLE;
                }
            }
            bam_mutex_unlock(&pool.mutex);
            if (body) OPENSSL_clear_free(body, BAM_PROFILE_MAX);
        }
        OPENSSL_cleanse(&job, sizeof(job));
    }
}

#ifdef _WIN32
static DWORD WINAPI verify_worker(LPVOID unused) {
    (void)unused;
    verify_worker_body();
    return 0;
}
#else
static void *verify_worker(void *unused) {
    (void)unused;
    verify_worker_body();
    return NULL;
}
#endif

static void stop_workers(void) {
    bam_mutex_lock(&pool.mutex);
    pool.stopping = 1;
    bam_cond_broadcast(&pool.pending);
    bam_mutex_unlock(&pool.mutex);
    for (unsigned i = 0; i < pool.count; ++i) bam_thread_join(&pool.workers[i]);
    bam_mutex_lock(&pool.mutex);
    for (unsigned i = 0; i < BAM_SESSIONS; ++i) {
        if (pool.sessions[i].token) release_session(&pool.sessions[i]);
    }
    OPENSSL_cleanse(pool.queue, sizeof(pool.queue));
    bam_mutex_unlock(&pool.mutex);
}

/* Called under the mutex, after OpenSSL has initialized. The exit hook runs
 * before library cleanup and waits only for already dispatched HTTPS calls. */
static int enqueue(Session *s, const char *proof) {
    if (pool.stopping || pool.queued == BAM_QUEUE) return 0;
    if (!pool.exit_hook) {
        if (atexit(stop_workers)) return 0;
        pool.exit_hook = 1;
    }
    while (pool.count < BAM_WORKERS) {
#ifdef _WIN32
        HANDLE th = CreateThread(NULL, 0, verify_worker, NULL, 0, NULL);
        if (!th) break;
        pool.workers[pool.count] = th;
#else
        if (pthread_create(&pool.workers[pool.count], NULL, verify_worker, NULL)) break;
#endif
        ++pool.count;
    }
    if (!pool.count) return 0;
    Request *r = &pool.queue[(pool.head + pool.queued) % BAM_QUEUE];
    r->token = s->token;
    memcpy(r->name, s->name, sizeof(r->name));
    memcpy(r->address, s->address, sizeof(r->address));
    memcpy(r->proof, proof, sizeof(r->proof));
    ++pool.queued;
    s->state = WAITING;
    bam_cond_signal(&pool.pending);
    return 1;
}

static int valid_name(const uint8_t *name, size_t len) {
    if (!name || !len || len > BAM_NAME_MAX) return 0;
    for (size_t i = 0; i < len; ++i) {
        unsigned c = name[i];
        if (!(c >= '0' && c <= '9') && !(c >= 'A' && c <= 'Z') &&
            !(c >= 'a' && c <= 'z') && c != '_') return 0;
    }
    return 1;
}

static int valid_address(const uint8_t *address, size_t len) {
    if (len >= BAM_ADDR_MAX || (len && !address)) return 0;
    for (size_t i = 0; i < len; ++i) {
        unsigned c = address[i];
        int ok = (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') ||
                 (c >= 'A' && c <= 'F') || c == '.' || c == ':';
        if (!ok) return 0;
    }
    if (len) {
        char tmp[BAM_ADDR_MAX];
        struct in_addr v4;
        struct in6_addr v6;
        memcpy(tmp, address, len);
        tmp[len] = '\0';
        if (inet_pton(AF_INET, tmp, &v4) != 1 && inet_pton(AF_INET6, tmp, &v6) != 1) return 0;
    }
    return 1;
}

/* Output is the eight-byte network-order nonce followed by X.509 SPKI. */
uint64_t bam_session_start(const uint8_t *name, size_t len, const uint8_t *address, size_t addr_len,
                           uint8_t *out, size_t size) {
    if (!valid_name(name, len) || !out || size != sizeof(pool.sessions[0].hello)) return 0;
    if (!bam_net_init()) return 0;
    if (!valid_address(address, addr_len)) return 0;
    uint64_t token = 0;
    bam_mutex_lock(&pool.mutex);
    if (!pool.stopping) for (unsigned i = 0; i < BAM_SESSIONS; ++i) {
        uint64_t next = ++pool.serial;
        if (!next) next = ++pool.serial;
        Session *s = &pool.sessions[next % BAM_SESSIONS];
        if (s->token) continue;
        s->ephemeral = EVP_PKEY_Q_keygen(NULL, NULL, "X25519");
        unsigned char *dst = s->hello + 8;
        if (s->ephemeral && RAND_bytes(s->hello, 8) == 1 &&
            i2d_PUBKEY(s->ephemeral, NULL) == BAM_PUBLIC &&
            i2d_PUBKEY(s->ephemeral, &dst) == BAM_PUBLIC) {
            memset(s->name, 0, sizeof(s->name));
            memcpy(s->name, name, len);
            memset(s->address, 0, sizeof(s->address));
            if (addr_len) memcpy(s->address, address, addr_len);
            memcpy(out, s->hello, size);
            token = s->token = next;
            s->state = SENT_KEY;
        } else {
            release_session(s);
        }
        break;
    }
    bam_mutex_unlock(&pool.mutex);
    return token;
}

static int derive(const uint8_t secret[32], const uint8_t salt[32], const char *label,
                  const char *context, uint8_t *out, size_t count) {
    char info[96];
    int n = snprintf(info, sizeof(info), "%s;%s", label, context);
    if (n <= 0 || (size_t)n >= sizeof(info)) return 0;
    EVP_PKEY_CTX *k = EVP_PKEY_CTX_new_id(EVP_PKEY_HKDF, NULL);
    size_t got = count;
    int ok = k && EVP_PKEY_derive_init(k) > 0 &&
             EVP_PKEY_CTX_set_hkdf_md(k, EVP_sha256()) > 0 &&
             EVP_PKEY_CTX_set1_hkdf_salt(k, salt, 32) > 0 &&
             EVP_PKEY_CTX_set1_hkdf_key(k, secret, 32) > 0 &&
             EVP_PKEY_CTX_add1_hkdf_info(k, (const unsigned char *)info, n) > 0 &&
             EVP_PKEY_derive(k, out, &got) > 0 && got == count;
    EVP_PKEY_CTX_free(k);
    return ok;
}

static int authenticate(const uint8_t key[32], const uint8_t *msg, size_t n, uint8_t out[32]) {
    size_t bytes = 0;
    return EVP_Q_mac(NULL, "HMAC", NULL, "SHA256", NULL, key, 32, msg, n, out, 32, &bytes)
           && bytes == 32;
}

/* The Java wire format uses the first 25 MAC bytes as unpadded Base32hex. */
static void session_id(const uint8_t mac[32], char out[BAM_DIGEST + 1]) {
    static const char alphabet[] = "0123456789ABCDEFGHIJKLMNOPQRSTUV";
    uint32_t acc = 0;
    unsigned have = 0, pos = 0;
    for (unsigned i = 0; i < 25; ++i) {
        acc = (acc << 8) | mac[i];
        have += 8;
        while (have >= 5) {
            have -= 5;
            out[pos++] = alphabet[(acc >> have) & 31];
        }
    }
    out[pos] = 0;
}

/* Protocol 779 specifies java.util.Random.nextBytes for the two IVs, seeded
 * with Arrays.hashCode of the accepted integrity tag. Keys and the server
 * nonce always come from OpenSSL. */
static void session_ivs(const uint8_t tag[32], uint8_t out[32]) {
    uint32_t hash = 1;
    for (unsigned i = 0; i < 32; ++i) hash = 31u * hash + (uint32_t)(int32_t)(int8_t)tag[i];
    const uint64_t mult = UINT64_C(0x5deece66d), mask = (UINT64_C(1) << 48) - 1;
    uint64_t next = ((uint64_t)(int64_t)(int32_t)hash ^ mult) & mask;
    for (unsigned i = 0; i < 32; i += 4) {
        next = (next * mult + 11) & mask;
        for (unsigned j = 0; j < 4; ++j) out[i+j] = (uint8_t)(next >> (16 + j * 8));
    }
}

static void network_long(uint8_t *out, uint64_t word) {
    for (unsigned i = 0; i < 8; ++i) out[i] = (uint8_t)(word >> (56 - 8*i));
}

/* Server is peer A. The transcript uses the canonical SPKI bytes, the
 * 26.4.1 protocol number, the server name "server" and the requested name. */
static int accept_peer(Session *s, const uint8_t *key, const uint8_t *signature) {
    unsigned char encoded[BAM_PUBLIC], *pub = encoded;
    const unsigned char *ptr = key;
    EVP_PKEY *peer = d2i_PUBKEY(NULL, &ptr, BAM_PUBLIC);
    EVP_PKEY_CTX *exchange = NULL;
    struct {
        uint8_t shared[32], auth[32], integrity[32], send[16], recv[16], tag[32], mac[32], iv[32];
        char proof[BAM_DIGEST + 1];
    } temp = {0};
    int ok = 0;
    if (!peer || ptr != key + BAM_PUBLIC || !EVP_PKEY_is_a(peer, "X25519") ||
        i2d_PUBKEY(peer, NULL) != BAM_PUBLIC || i2d_PUBKEY(peer, &pub) != BAM_PUBLIC ||
        memcmp(key, encoded, BAM_PUBLIC)) goto done;
    exchange = EVP_PKEY_CTX_new(s->ephemeral, NULL);
    size_t n = sizeof(temp.shared);
    if (!exchange || EVP_PKEY_derive_init(exchange) <= 0 ||
        EVP_PKEY_derive_set_peer(exchange, peer) <= 0 ||
        EVP_PKEY_derive(exchange, temp.shared, &n) <= 0 || n != sizeof(temp.shared)) goto done;

    uint8_t salt[32];
    memcpy(salt, s->hello, 8);
    network_long(salt + 8, UINT64_C(3195254534265565831));
    network_long(salt + 16, UINT64_C(8302438179253405948));
    network_long(salt + 24, UINT64_C(6794457759077931664));
    char auth[48], conn[64];
    snprintf(auth, sizeof(auth), "a=server;b=%s", s->name);
    snprintf(conn, sizeof(conn), "%s;protocol=779", auth);
    if (!derive(temp.shared, salt, "verify", auth, temp.integrity, 32)) goto done;

    uint8_t msg[160] = {0, 0, 3, 11, '+'};
    size_t pos = 5;
    memcpy(msg + pos, s->hello, 8);
    pos += 8;
    msg[pos++] = '+';
    msg[pos++] = 1;
    memcpy(msg + pos, "+server+", 8);
    pos += 8;
    memcpy(msg + pos, s->hello + 8, BAM_PUBLIC);
    pos += BAM_PUBLIC;
    msg[pos++] = '+';
    size_t name_len = strlen(s->name);
    memcpy(msg + pos, s->name, name_len);
    pos += name_len;
    msg[pos++] = '+';
    memcpy(msg + pos, key, BAM_PUBLIC);
    pos += BAM_PUBLIC;
    if (!authenticate(temp.integrity, msg, pos, temp.tag) ||
        CRYPTO_memcmp(temp.tag, signature, sizeof(temp.tag))) goto done;
    if (!derive(temp.shared, salt, "a_to_b", conn, temp.send, 16) ||
        !derive(temp.shared, salt, "b_to_a", conn, temp.recv, 16) ||
        !derive(temp.shared, salt, "authenticate", auth, temp.auth, 32)) goto done;

    memcpy(msg, s->hello + 8, BAM_PUBLIC);
    msg[BAM_PUBLIC] = '+';
    memcpy(msg + BAM_PUBLIC + 1, key, BAM_PUBLIC);
    if (!authenticate(temp.auth, msg, 2 * BAM_PUBLIC + 1, temp.mac)) goto done;
    session_id(temp.mac, temp.proof);
    session_ivs(temp.tag, temp.iv);
    s->incoming = EVP_CIPHER_CTX_new();
    s->outgoing = EVP_CIPHER_CTX_new();
    if (!s->incoming || !s->outgoing ||
        EVP_EncryptInit_ex(s->outgoing, EVP_aes_128_cfb8(), NULL, temp.send, temp.iv) != 1 ||
        EVP_DecryptInit_ex(s->incoming, EVP_aes_128_cfb8(), NULL, temp.recv, temp.iv + 16) != 1)
        goto done;
    ok = enqueue(s, temp.proof);
done:
    EVP_PKEY_CTX_free(exchange);
    EVP_PKEY_free(peer);
    EVP_PKEY_free(s->ephemeral);
    s->ephemeral = NULL;
    OPENSSL_cleanse(&temp, sizeof(temp));
    return ok;
}

int32_t bam_session_key(uint64_t token, const uint8_t *key, size_t len,
                        const uint8_t *signature, size_t size) {
    if (!key || !signature || len != BAM_PUBLIC || size != 32) return 0;
    bam_mutex_lock(&pool.mutex);
    Session *s = lookup(token);
    int ok = 0;
    if (s && s->state == SENT_KEY) {
        if (accept_peer(s, key, signature)) ok = 1;
        else s->state = REJECTED;
    }
    bam_mutex_unlock(&pool.mutex);
    return ok;
}

/* Zero is pending, positive is the exact length of the JSON profile.
 * Query its length before allocating so waiting logins need no buffer. */
int32_t bam_session_result(uint64_t token, uint8_t *out, size_t size) {
    bam_mutex_lock(&pool.mutex);
    Session *s = lookup(token);
    int result = -2;
    if (s && s->state == WAITING) result = 0;
    if (s && s->state == REJECTED) result = -1;
    if (s && s->state == READY) {
        if (!size) result = (int)s->profile_size;
        else if (out && size == s->profile_size) {
            result = (int)s->profile_size;
            memcpy(out, s->profile, size);
            OPENSSL_clear_free(s->profile, BAM_PROFILE_MAX);
            s->profile = NULL;
            s->state = CONFIGURING;
        }
    }
    bam_mutex_unlock(&pool.mutex);
    return result;
}

int32_t bam_session_stream(uint64_t token, uint8_t outgoing, uint8_t *bytes, size_t size) {
    if ((size && !bytes) || size > INT_MAX || outgoing > 1) return 0;
    bam_mutex_lock(&pool.mutex);
    Session *s = lookup(token);
    int ok = 0;
    if (s && s->state == CONFIGURING) {
        int n = 0;
        EVP_CIPHER_CTX *ctx = outgoing ? s->outgoing : s->incoming;
        ok = !size || (EVP_CipherUpdate(ctx, bytes, &n, bytes, (int)size) == 1 && n == (int)size);
        if (!ok) s->state = REJECTED;
    }
    bam_mutex_unlock(&pool.mutex);
    return ok;
}

int32_t bam_session_release(uint64_t token) {
    bam_mutex_lock(&pool.mutex);
    Session *s = lookup(token);
    if (s) release_session(s);
    bam_mutex_unlock(&pool.mutex);
    return 0;
}
