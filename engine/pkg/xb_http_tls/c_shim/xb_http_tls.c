/* SPDX-License-Identifier: MIT
 *
 * xb_http_tls.c — clean OpenSSL 3 TLS 1.2/1.3 HTTPS client shim for XBeichen.
 *
 * Capabilities:
 *   - GET: exact lowercase `https://piston-meta.mojang.com[:443]/...` and
 *     `https://piston-data.mojang.com[:443]/...` only (manifest + 64,187,408-byte
 *     server jar).  Synchronous off-tick call returning an opaque handle so the
 *     Blood wrapper allocates the exact body size once.
 *   - POST: exact lowercase `https://discord.com[:443]/...` and
 *     `https://discordapp.com[:443]/...` only, executed on a single lazy
 *     process-local bounded FIFO pthread.  `submit` copies bounded inputs and
 *     never blocks on network, DNS, or queue capacity.  An explicit
 *     `loopback_port > 0` redirects ONLY already-validated Discord TCP
 *     connections to `127.0.0.1:loopback_port` while keeping the original SNI,
 *     certificate hostname verification, HTTP `Host`, and path intact.
 *
 * Security invariants:
 *   - TLS 1.2 minimum, TLS 1.3 maximum, SSL_VERIFY_PEER, no compression.
 *   - System CA trust via SSL_CTX_set_default_verify_paths, or strict
 *     SSL_CERT_FILE-only loading when SSL_CERT_FILE is set and non-empty
 *     (fail-closed, zero fallback trust).
 *   - Strict SNI, X509_CHECK_FLAG_NO_PARTIAL_WILDCARDS, SSL_set1_host,
 *     SSL_get_verify_result == X509_V_OK, and non-NULL peer certificate.
 *   - Bounded DNS (detached capped helper pool, never SIGALRM), bounded TCP
 *     connect, bounded handshake, idle and overall monotonic deadlines.
 *   - Strict HTTP/1.1 CRLF framing, RFC 9112 smuggling checks, chunked decoding,
 *     and TLS close_notify check on close-delimited bodies.
 *   - Per-thread SIGPIPE masking + pending cleanup (never mutates process
 *     signal handlers).
 *   - Never logs URLs, paths (which may hold webhook tokens), headers, bodies,
 *     or credentials.  Sensitive buffers are cleansed with OPENSSL_cleanse.
 */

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
#else
#define _POSIX_C_SOURCE 200809L
#endif
#define OPENSSL_API_COMPAT 0x30000000L

#include <openssl/bio.h>
#include <openssl/crypto.h>
#include <openssl/evp.h>
#include <openssl/err.h>
#include <openssl/ssl.h>
#include <openssl/tls1.h>
#include <openssl/x509.h>
#include <openssl/x509_vfy.h>
#include <openssl/x509v3.h>

#ifdef _WIN32
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <wincrypt.h>
#define xb_strncasecmp _strnicmp
#ifndef EINTR
#define EINTR 4
#endif
#ifndef ETIMEDOUT
#define ETIMEDOUT 138
#endif
#else
#include <arpa/inet.h>
#include <fcntl.h>
#include <netdb.h>
#include <netinet/in.h>
#include <poll.h>
#include <pthread.h>
#include <signal.h>
#include <strings.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>
#define xb_strncasecmp strncasecmp
#endif
#include <errno.h>
#include <limits.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define XB_MODE_GET  0
#define XB_MODE_POST 1

#define XB_MAX_URL            2048u
#define XB_MAX_PATH           2048u
#define XB_MAX_POST_BODY      262144u
#define XB_MAX_AUTH_HEADER    2048u
#define XB_MAX_GET_LIMIT      134217728u /* 128 MiB (fits 64,187,408-byte jar) */
#define XB_GET_INIT_CAP       65536u
#define XB_MAX_HTTP_HEADER    32768u
#define XB_MAX_HTTP_HEADERS   128u
#define XB_MAX_CHUNK_LINE     1024u
#define XB_MAX_TRAILERS       8192u
#define XB_MAX_TRAILER_LINES  64u
#define XB_MAX_POST_RESP_BODY 1048576u
#define XB_MAX_INTERIM_RESP   4

#define XB_MAX_GET_HANDLES    32u
#define XB_MAX_DNS_THREADS    4u
#define XB_MAX_DNS_ADDRS      8u
#define XB_QUEUE_CAP          32u
#define XB_STATUS_CAP         128u

#define XB_DNS_TIMEOUT_MS       5000u
#define XB_CONNECT_TIMEOUT_MS   5000u
#define XB_HANDSHAKE_TIMEOUT_MS 10000u
#define XB_IO_IDLE_TIMEOUT_MS   15000u
#define XB_GET_DEADLINE_MS      120000u
#define XB_POST_DEADLINE_MS     10000u
#define XB_SHUTDOWN_GRACE_MS    1000u
#define XB_SHUTDOWN_WAIT_MS     5000u

/* Negative failure codes emitted by poll_status (0 = empty, 100..599 = HTTP). */
#define XB_ERR_INVALID   (-1)
#define XB_ERR_DNS       (-2)
#define XB_ERR_CONNECT   (-3)
#define XB_ERR_TLS       (-4)
#define XB_ERR_IO        (-5)
#define XB_ERR_HTTP      (-6)
#define XB_ERR_SHUTDOWN  (-7)
#define XB_ERR_TRUST     (-8)

/* ------------------------------------------------------------------------- */
/* Platform abstraction (POSIX + Win32)                                      */
/* ------------------------------------------------------------------------- */

#ifdef _WIN32
typedef SOCKET xb_sock_t;
typedef SRWLOCK xb_mutex_t;
typedef CONDITION_VARIABLE xb_cond_t;
typedef HANDLE xb_thread_t;
typedef int xb_sockopt_len_t;
typedef WSAPOLLFD xb_pollfd_t;

#define XB_SOCK_INVALID INVALID_SOCKET
#define XB_MUTEX_INIT SRWLOCK_INIT
#define XB_POLLIN POLLRDNORM
#define XB_POLLOUT POLLWRNORM
#define XB_POLLERR POLLERR
#define XB_POLLHUP POLLHUP
#define XB_POLLNVAL POLLNVAL
#define XB_SOCK_EINTR WSAEINTR

static void xb_mutex_lock(xb_mutex_t *m) { AcquireSRWLockExclusive(m); }
static void xb_mutex_unlock(xb_mutex_t *m) { ReleaseSRWLockExclusive(m); }
static void xb_cond_destroy(xb_cond_t *c) { (void)c; }
static void xb_cond_signal(xb_cond_t *c) { WakeConditionVariable(c); }
static void xb_cond_broadcast(xb_cond_t *c) { WakeAllConditionVariable(c); }
static void xb_cond_wait(xb_cond_t *c, xb_mutex_t *m) {
    (void)SleepConditionVariableSRW(c, m, INFINITE, 0);
}
static void xb_sock_close(xb_sock_t s) {
    if (s != XB_SOCK_INVALID) {
        closesocket(s);
    }
}
static int xb_sock_valid(xb_sock_t s) { return s != XB_SOCK_INVALID; }
static int xb_last_sock_error(void) { return (int)WSAGetLastError(); }

static INIT_ONCE g_xb_wsa_once = INIT_ONCE_STATIC_INIT;
static BOOL CALLBACK xb_wsa_init_once(PINIT_ONCE once, PVOID param, PVOID *ctx) {
    (void)once;
    (void)param;
    (void)ctx;
    WSADATA wsa;
    return WSAStartup(MAKEWORD(2, 2), &wsa) == 0 ? TRUE : FALSE;
}
static int xb_net_init(void) {
    return InitOnceExecuteOnce(&g_xb_wsa_once, xb_wsa_init_once, NULL, NULL) ? 1 : 0;
}
#else
typedef int xb_sock_t;
typedef pthread_mutex_t xb_mutex_t;
typedef pthread_cond_t xb_cond_t;
typedef pthread_t xb_thread_t;
typedef socklen_t xb_sockopt_len_t;
typedef struct pollfd xb_pollfd_t;

#define XB_SOCK_INVALID (-1)
#define XB_MUTEX_INIT PTHREAD_MUTEX_INITIALIZER
#define XB_POLLIN POLLIN
#define XB_POLLOUT POLLOUT
#define XB_POLLERR POLLERR
#define XB_POLLHUP POLLHUP
#define XB_POLLNVAL POLLNVAL
#define XB_SOCK_EINTR EINTR

static void xb_mutex_lock(xb_mutex_t *m) { (void)pthread_mutex_lock(m); }
static void xb_mutex_unlock(xb_mutex_t *m) { (void)pthread_mutex_unlock(m); }
static void xb_cond_destroy(xb_cond_t *c) { (void)pthread_cond_destroy(c); }
static void xb_cond_signal(xb_cond_t *c) { (void)pthread_cond_signal(c); }
static void xb_cond_broadcast(xb_cond_t *c) { (void)pthread_cond_broadcast(c); }
static void xb_cond_wait(xb_cond_t *c, xb_mutex_t *m) { (void)pthread_cond_wait(c, m); }
static void xb_sock_close(xb_sock_t s) {
    if (s >= 0) {
        close(s);
    }
}
static int xb_sock_valid(xb_sock_t s) { return s >= 0; }
static int xb_last_sock_error(void) { return errno; }
static int xb_net_init(void) { return 1; }
#endif

/* ------------------------------------------------------------------------- */
/* Time helpers (monotonic clock, overflow-safe)                             */
/* ------------------------------------------------------------------------- */

static uint64_t xb_min_u64(uint64_t a, uint64_t b) {
    return a < b ? a : b;
}

static int xb_now_ms(uint64_t *out) {
#ifdef _WIN32
    *out = (uint64_t)GetTickCount64();
    return 1;
#else
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0) {
        return 0;
    }
    if (ts.tv_sec < 0 || ts.tv_nsec < 0 || ts.tv_nsec >= 1000000000L) {
        return 0;
    }
    uint64_t sec = (uint64_t)ts.tv_sec;
    if (sec > (UINT64_MAX - 1000u) / 1000u) {
        return 0;
    }
    *out = sec * 1000u + (uint64_t)ts.tv_nsec / 1000000u;
    return 1;
#endif
}

static uint64_t xb_deadline_after(uint64_t now_ms, uint64_t delta_ms) {
    if (delta_ms > UINT64_MAX - now_ms) {
        return UINT64_MAX;
    }
    return now_ms + delta_ms;
}

static int xb_refresh_idle_deadline(uint64_t overall_deadline_ms, uint64_t *out) {
    uint64_t now = 0;
    if (!xb_now_ms(&now) || now >= overall_deadline_ms) {
        return 0;
    }
    *out = xb_min_u64(overall_deadline_ms, xb_deadline_after(now, XB_IO_IDLE_TIMEOUT_MS));
    return 1;
}

#ifndef _WIN32
static void xb_timespec_from_ms(uint64_t ms, struct timespec *ts) {
    ts->tv_sec = (time_t)(ms / 1000u);
    ts->tv_nsec = (long)((ms % 1000u) * 1000000u);
}
#endif

static int xb_cond_init_monotonic(xb_cond_t *cond) {
#ifdef _WIN32
    InitializeConditionVariable(cond);
    return 1;
#elif defined(__linux__)
    pthread_condattr_t attr;
    if (pthread_condattr_init(&attr) != 0) {
        return 0;
    }
    int ok = (pthread_condattr_setclock(&attr, CLOCK_MONOTONIC) == 0 &&
              pthread_cond_init(cond, &attr) == 0);
    (void)pthread_condattr_destroy(&attr);
    return ok;
#else
    return pthread_cond_init(cond, NULL) == 0;
#endif
}

static int xb_cond_timedwait_deadline(xb_cond_t *cond, xb_mutex_t *mu,
                                      uint64_t mono_deadline_ms) {
    uint64_t now = 0;
    if (!xb_now_ms(&now) || now >= mono_deadline_ms) {
        return ETIMEDOUT;
    }
#ifdef _WIN32
    uint64_t rem_ms = mono_deadline_ms - now;
    DWORD wait_ms = rem_ms > (uint64_t)0x7fffffffu
        ? (DWORD)0x7fffffffu
        : (DWORD)rem_ms;
    if (SleepConditionVariableSRW(cond, mu, wait_ms, 0)) {
        return 0;
    }
    {
        DWORD err = GetLastError();
        if (err == ERROR_TIMEOUT) {
            return ETIMEDOUT;
        }
        return err == ERROR_INVALID_PARAMETER ? EINVAL : (int)err;
    }
#elif defined(__linux__)
    struct timespec ts;
    xb_timespec_from_ms(mono_deadline_ms, &ts);
    return pthread_cond_timedwait(cond, mu, &ts);
#else
    uint64_t rem_ms = mono_deadline_ms - now;
    struct timespec rt;
    if (clock_gettime(CLOCK_REALTIME, &rt) != 0) {
        return EINVAL;
    }
    uint64_t rt_sec = (uint64_t)rt.tv_sec;
    uint64_t rt_nsec = (uint64_t)rt.tv_nsec;
    uint64_t add_sec = rem_ms / 1000u;
    uint64_t add_nsec = (rem_ms % 1000u) * 1000000u;
    rt_nsec += add_nsec;
    if (rt_nsec >= 1000000000u) {
        rt_nsec -= 1000000000u;
        add_sec += 1u;
    }
    if (add_sec > UINT64_MAX - rt_sec) {
        return EINVAL;
    }
    struct timespec ts;
    ts.tv_sec = (time_t)(rt_sec + add_sec);
    ts.tv_nsec = (long)rt_nsec;
    return pthread_cond_timedwait(cond, mu, &ts);
#endif
}

/* ------------------------------------------------------------------------- */
/* Per-thread SIGPIPE guard (never alters process-wide signal handlers)      */
/* ------------------------------------------------------------------------- */

#ifdef _WIN32
typedef struct XbSigpipeGuard {
    int active;
} XbSigpipeGuard;

static void xb_sigpipe_enter(XbSigpipeGuard *g) {
    g->active = 0;
}

static void xb_sigpipe_leave(XbSigpipeGuard *g) {
    (void)g;
}
#else
typedef struct XbSigpipeGuard {
    sigset_t old_mask;
    int active;
    int was_pending;
} XbSigpipeGuard;

static void xb_sigpipe_enter(XbSigpipeGuard *g) {
    g->active = 0;
    g->was_pending = 0;
    sigset_t block;
    sigset_t pending;
    sigemptyset(&block);
    sigaddset(&block, SIGPIPE);
    if (pthread_sigmask(SIG_BLOCK, &block, &g->old_mask) != 0) {
        return;
    }
    g->active = 1;
    if (sigpending(&pending) == 0 && sigismember(&pending, SIGPIPE) == 1) {
        g->was_pending = 1;
    }
}

static void xb_sigpipe_leave(XbSigpipeGuard *g) {
    if (!g->active) {
        return;
    }
    if (!g->was_pending) {
        sigset_t block;
        sigemptyset(&block);
        sigaddset(&block, SIGPIPE);
        struct timespec zero = {0, 0};
        for (;;) {
            int r = sigtimedwait(&block, NULL, &zero);
            if (r >= 0) {
                continue;
            }
            if (errno == EINTR) {
                continue;
            }
            break;
        }
    }
    (void)pthread_sigmask(SIG_SETMASK, &g->old_mask, NULL);
    g->active = 0;
}
#endif

static void xb_write_err(uint8_t *err_out, size_t err_cap, const char *msg) {
    if (!err_out || err_cap == 0u) {
        return;
    }
    size_t n = msg ? strlen(msg) : 0u;
    if (n >= err_cap) {
        n = err_cap - 1u;
    }
    if (n > 0u) {
        memcpy(err_out, msg, n);
    }
    err_out[n] = '\0';
}

/* ------------------------------------------------------------------------- */
/* Strict URL and header validation (defense in depth with Blood wrappers)   */
/* ------------------------------------------------------------------------- */

static int xb_exact_eq(const uint8_t *p, size_t len, const char *lit) {
    size_t llen = strlen(lit);
    if (len != llen) {
        return 0;
    }
    return memcmp(p, lit, llen) == 0;
}

static int xb_parse_url(const uint8_t *url, size_t url_len, int mode,
                        char host_out[64], char path_out[XB_MAX_PATH + 1u],
                        size_t *path_len_out) {
    if (!url || url_len < 10u || url_len > XB_MAX_URL) {
        return 0;
    }
    if (memcmp(url, "https://", 8u) != 0) {
        return 0;
    }
    for (size_t i = 0u; i < url_len; i++) {
        uint8_t c = url[i];
        /* Printable ASCII excluding whitespace, CTLs, '\\', and '#' */
        if (c < 0x21u || c > 0x7eu || c == '\\' || c == '#') {
            return 0;
        }
    }
    size_t slash = url_len;
    for (size_t i = 8u; i < url_len; i++) {
        if (url[i] == '/') {
            slash = i;
            break;
        }
    }
    if (slash == url_len || slash == 8u) {
        return 0;
    }
    size_t colon = slash;
    for (size_t i = 8u; i < slash; i++) {
        uint8_t c = url[i];
        if (c == '@' || c == '?') {
            return 0;
        }
        if (c == ':') {
            if (colon != slash) {
                return 0;
            }
            colon = i;
        }
    }
    size_t host_end = slash;
    if (colon != slash) {
        if (!xb_exact_eq(url + colon + 1u, slash - (colon + 1u), "443")) {
            return 0;
        }
        host_end = colon;
    }
    const uint8_t *host = url + 8u;
    size_t host_len = host_end - 8u;
    int allowed = 0;
    if (mode == XB_MODE_GET) {
        allowed = xb_exact_eq(host, host_len, "piston-meta.mojang.com") ||
                  xb_exact_eq(host, host_len, "piston-data.mojang.com") ||
                  xb_exact_eq(host, host_len, "discovery.minecraftservices.com") ||
                  xb_exact_eq(host, host_len, "api.minecraftservices.com");
    } else if (mode == XB_MODE_POST) {
        allowed = xb_exact_eq(host, host_len, "discord.com") ||
                  xb_exact_eq(host, host_len, "discordapp.com");
    }
    if (!allowed || host_len == 0u || host_len >= 64u) {
        return 0;
    }
    size_t path_len = url_len - slash;
    if (path_len == 0u || path_len > XB_MAX_PATH || url[slash] != '/') {
        return 0;
    }
    if (path_len > 1u && url[slash + 1u] == '/') {
        return 0;
    }
    memcpy(host_out, host, host_len);
    host_out[host_len] = '\0';
    memcpy(path_out, url + slash, path_len);
    path_out[path_len] = '\0';
    *path_len_out = path_len;
    return 1;
}

static int xb_validate_auth(const uint8_t *auth, size_t auth_len) {
    if (auth_len == 0u) {
        return 1;
    }
    if (!auth || auth_len > XB_MAX_AUTH_HEADER) {
        return 0;
    }
    if (auth[0] == ' ' || auth[auth_len - 1u] == ' ') {
        return 0;
    }
    for (size_t i = 0u; i < auth_len; i++) {
        uint8_t c = auth[i];
        if (c < 0x20u || c > 0x7eu) {
            return 0;
        }
    }
    return 1;
}

/* ------------------------------------------------------------------------- */
/* Generation-stamped handle table for GET response buffers                  */
/* ------------------------------------------------------------------------- */

typedef struct XbGetBuf {
    uint8_t *data;
    size_t len;
} XbGetBuf;

typedef struct XbGetSlot {
    XbGetBuf *buf;
    uint32_t gen;
    uint8_t used;
} XbGetSlot;

static xb_mutex_t g_handle_mu = XB_MUTEX_INIT;
static XbGetSlot g_get_slots[XB_MAX_GET_HANDLES];
static uint32_t g_get_gen = 1u;

static uint64_t xb_get_handle_add(XbGetBuf *buf) {
    if (!buf) {
        return 0u;
    }
    uint64_t out = 0u;
    xb_mutex_lock(&g_handle_mu);
    for (size_t i = 0u; i < XB_MAX_GET_HANDLES; i++) {
        if (!g_get_slots[i].used) {
            uint32_t g = g_get_gen + 1u;
            if (g == 0u) {
                g = 1u;
            }
            g_get_gen = g;
            g_get_slots[i].buf = buf;
            g_get_slots[i].gen = g;
            g_get_slots[i].used = 1u;
            out = ((uint64_t)g << 16) | (uint64_t)(i + 1u);
            break;
        }
    }
    xb_mutex_unlock(&g_handle_mu);
    return out;
}

static XbGetSlot *xb_get_slot_locked(uint64_t handle) {
    if (handle == 0u) {
        return NULL;
    }
    uint64_t low = handle & 0xffffu;
    uint32_t g = (uint32_t)(handle >> 16);
    if (low == 0u || g == 0u) {
        return NULL;
    }
    size_t idx = (size_t)(low - 1u);
    if (idx >= XB_MAX_GET_HANDLES) {
        return NULL;
    }
    if (!g_get_slots[idx].used || g_get_slots[idx].gen != g || !g_get_slots[idx].buf) {
        return NULL;
    }
    return &g_get_slots[idx];
}

int64_t xb_http_tls_get_len(uint64_t handle) {
    int64_t len = -1;
    xb_mutex_lock(&g_handle_mu);
    XbGetSlot *slot = xb_get_slot_locked(handle);
    if (slot && slot->buf->len <= (size_t)INT64_MAX) {
        len = (int64_t)slot->buf->len;
    }
    xb_mutex_unlock(&g_handle_mu);
    return len;
}

int64_t xb_http_tls_get_copy(uint64_t handle, uint8_t *out, size_t cap) {
    int64_t ret = -1;
    xb_mutex_lock(&g_handle_mu);
    XbGetSlot *slot = xb_get_slot_locked(handle);
    if (slot) {
        XbGetBuf *buf = slot->buf;
        if (buf->len <= cap && (buf->len == 0u || (out != NULL && buf->data != NULL))) {
            if (buf->len > 0u) {
                memcpy(out, buf->data, buf->len);
            }
            ret = (int64_t)buf->len;
        }
    }
    xb_mutex_unlock(&g_handle_mu);
    return ret;
}

int32_t xb_http_tls_get_free(uint64_t handle) {
    XbGetBuf *buf = NULL;
    xb_mutex_lock(&g_handle_mu);
    XbGetSlot *slot = xb_get_slot_locked(handle);
    if (slot) {
        buf = slot->buf;
        slot->buf = NULL;
        slot->used = 0u;
    }
    xb_mutex_unlock(&g_handle_mu);
    if (buf) {
        free(buf->data);
        buf->data = NULL;
        buf->len = 0u;
        free(buf);
    }
    return 0;
}

/* ------------------------------------------------------------------------- */
/* Global shutdown stop flag (leaf atomic read without locking g_mu)         */
/* ------------------------------------------------------------------------- */

static atomic_int g_stop_atomic = 0;

/* ------------------------------------------------------------------------- */
/* Bounded DNS helper (capped detached threads, refcounted job, no SIGALRM)  */
/* ------------------------------------------------------------------------- */

typedef struct XbResolvedAddrs {
    struct sockaddr_storage addrs[XB_MAX_DNS_ADDRS];
    xb_sockopt_len_t lens[XB_MAX_DNS_ADDRS];
    size_t count;
} XbResolvedAddrs;

typedef struct XbDnsJob {
    char host[64];
    char port[16];
    XbResolvedAddrs result;
    int done;
    int ok;
    int refs;
} XbDnsJob;

static xb_mutex_t g_dns_mu = XB_MUTEX_INIT;
static xb_cond_t g_dns_cond;
static int g_dns_cond_init = 0;
static size_t g_dns_active = 0u;

static void xb_dns_thread_body(XbDnsJob *job) {
    XbResolvedAddrs local;
    memset(&local, 0, sizeof(local));

    struct addrinfo hints;
    memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_UNSPEC;
    hints.ai_socktype = SOCK_STREAM;
    hints.ai_protocol = IPPROTO_TCP;

    struct addrinfo *res = NULL;
    if (getaddrinfo(job->host, job->port, &hints, &res) == 0 && res != NULL) {
        for (struct addrinfo *ai = res; ai != NULL && local.count < XB_MAX_DNS_ADDRS; ai = ai->ai_next) {
            if (!ai->ai_addr || ai->ai_addrlen == 0 ||
                (size_t)ai->ai_addrlen > sizeof(local.addrs[0])) {
                continue;
            }
            memcpy(&local.addrs[local.count], ai->ai_addr, (size_t)ai->ai_addrlen);
            local.lens[local.count] = ai->ai_addrlen;
            local.count++;
        }
        freeaddrinfo(res);
    }

    xb_mutex_lock(&g_dns_mu);
    job->result = local;
    job->ok = local.count > 0u ? 1 : 0;
    job->done = 1;
    if (g_dns_active > 0u) {
        g_dns_active--;
    }
    job->refs--;
    int do_free = (job->refs == 0);
    (void)xb_cond_broadcast(&g_dns_cond);
    xb_mutex_unlock(&g_dns_mu);

    if (do_free) {
        free(job);
    }
}

#ifdef _WIN32
static DWORD WINAPI xb_dns_thread_main(LPVOID arg) {
    xb_dns_thread_body((XbDnsJob *)arg);
    return 0;
}
#else
static void *xb_dns_thread_main(void *arg) {
    xb_dns_thread_body((XbDnsJob *)arg);
    return NULL;
}
#endif

static void xb_dns_broadcast_stop(void) {
    xb_mutex_lock(&g_dns_mu);
    if (g_dns_cond_init) {
        (void)xb_cond_broadcast(&g_dns_cond);
    }
    xb_mutex_unlock(&g_dns_mu);
}

/* Returns 0 on success, XB_ERR_DNS on failure/timeout/saturation,
 * XB_ERR_SHUTDOWN if wake_on_stop triggers. */
static int xb_resolve_bounded(const char *host, uint16_t port,
                              uint64_t dns_deadline_ms, int wake_on_stop,
                              XbResolvedAddrs *out) {
    memset(out, 0, sizeof(*out));
    XbDnsJob *job = (XbDnsJob *)calloc(1u, sizeof(*job));
    if (!job) {
        return XB_ERR_INVALID;
    }
    size_t hlen = strlen(host);
    if (hlen == 0u || hlen >= sizeof(job->host)) {
        free(job);
        return XB_ERR_INVALID;
    }
    memcpy(job->host, host, hlen + 1u);
    int pn = snprintf(job->port, sizeof(job->port), "%u", (unsigned)port);
    if (pn <= 0 || (size_t)pn >= sizeof(job->port)) {
        free(job);
        return XB_ERR_INVALID;
    }
    job->refs = 2;

    xb_mutex_lock(&g_dns_mu);
    if (!g_dns_cond_init) {
        if (!xb_cond_init_monotonic(&g_dns_cond)) {
            xb_mutex_unlock(&g_dns_mu);
            free(job);
            return XB_ERR_INVALID;
        }
        g_dns_cond_init = 1;
    }
    if (wake_on_stop && atomic_load(&g_stop_atomic)) {
        xb_mutex_unlock(&g_dns_mu);
        free(job);
        return XB_ERR_SHUTDOWN;
    }
    if (g_dns_active >= XB_MAX_DNS_THREADS) {
        xb_mutex_unlock(&g_dns_mu);
        free(job);
        return XB_ERR_DNS;
    }

#ifdef _WIN32
    HANDLE th = CreateThread(NULL, 0, xb_dns_thread_main, job, 0, NULL);
    if (!th) {
        xb_mutex_unlock(&g_dns_mu);
        free(job);
        return XB_ERR_DNS;
    }
    (void)CloseHandle(th);
#else
    pthread_attr_t attr;
    if (pthread_attr_init(&attr) != 0) {
        xb_mutex_unlock(&g_dns_mu);
        free(job);
        return XB_ERR_DNS;
    }
    if (pthread_attr_setdetachstate(&attr, PTHREAD_CREATE_DETACHED) != 0) {
        (void)pthread_attr_destroy(&attr);
        xb_mutex_unlock(&g_dns_mu);
        free(job);
        return XB_ERR_DNS;
    }
    pthread_t th;
    int cr = pthread_create(&th, &attr, xb_dns_thread_main, job);
    (void)pthread_attr_destroy(&attr);
    if (cr != 0) {
        xb_mutex_unlock(&g_dns_mu);
        free(job);
        return XB_ERR_DNS;
    }
#endif
    g_dns_active++;

    int rc = XB_ERR_DNS;
    for (;;) {
        if (job->done) {
            if (job->ok && job->result.count > 0u) {
                *out = job->result;
                rc = 0;
            } else {
                rc = XB_ERR_DNS;
            }
            break;
        }
        if (wake_on_stop && atomic_load(&g_stop_atomic)) {
            rc = XB_ERR_SHUTDOWN;
            break;
        }
        int wr = xb_cond_timedwait_deadline(&g_dns_cond, &g_dns_mu, dns_deadline_ms);
        if (wr == ETIMEDOUT) {
            if (!job->done) {
                rc = XB_ERR_DNS;
                break;
            }
        } else if (wr != 0 && wr != EINTR) {
            rc = XB_ERR_DNS;
            break;
        }
    }
    job->refs--;
    int do_free = (job->refs == 0);
    xb_mutex_unlock(&g_dns_mu);
    if (do_free) {
        free(job);
    }
    return rc;
}

/* ------------------------------------------------------------------------- */
/* Non-blocking socket polling, TCP connect, and TLS 1.2/1.3 setup           */
/* ------------------------------------------------------------------------- */

static void xb_drain_wake_fd(xb_sock_t wake_fd) {
    if (!xb_sock_valid(wake_fd)) {
        return;
    }
#ifdef _WIN32
    char buf[64];
    for (;;) {
        int n = recv(wake_fd, buf, (int)sizeof(buf), 0);
        if (n > 0) {
            continue;
        }
        if (n < 0 && WSAGetLastError() == WSAEINTR) {
            continue;
        }
        break;
    }
#else
    uint8_t buf[64];
    for (;;) {
        ssize_t n = read(wake_fd, buf, sizeof(buf));
        if (n > 0) {
            continue;
        }
        if (n < 0 && errno == EINTR) {
            continue;
        }
        break;
    }
#endif
}

/* Returns 1 ready, 0 timeout, -1 socket error, XB_ERR_SHUTDOWN on wake stop. */
static int xb_poll_fd(xb_sock_t fd, short events, xb_sock_t wake_fd, uint64_t deadline_ms) {
    for (;;) {
        if (xb_sock_valid(wake_fd) && atomic_load(&g_stop_atomic)) {
            return XB_ERR_SHUTDOWN;
        }
        uint64_t now = 0;
        if (!xb_now_ms(&now) || now >= deadline_ms) {
            return 0;
        }
        uint64_t rem = deadline_ms - now;
        int timeout = rem > 1000u ? 1000 : (int)rem;
        xb_pollfd_t pfds[2];
        size_t nfds = 1u;
        pfds[0].fd = fd;
        pfds[0].events = events;
        pfds[0].revents = 0;
        if (xb_sock_valid(wake_fd)) {
            pfds[1].fd = wake_fd;
            pfds[1].events = XB_POLLIN;
            pfds[1].revents = 0;
            nfds = 2u;
        }
#ifdef _WIN32
        int r = WSAPoll(pfds, (ULONG)nfds, timeout);
#else
        int r = poll(pfds, (nfds_t)nfds, timeout);
#endif
        if (r > 0) {
            if (xb_sock_valid(wake_fd) && pfds[1].revents != 0) {
                xb_drain_wake_fd(wake_fd);
                if (atomic_load(&g_stop_atomic)) {
                    return XB_ERR_SHUTDOWN;
                }
            }
            if (pfds[0].revents & XB_POLLNVAL) {
                return -1;
            }
            if (pfds[0].revents & (XB_POLLERR | XB_POLLHUP | events)) {
                return 1;
            }
            continue;
        }
        if (r == 0) {
            continue;
        }
        if (xb_last_sock_error() == XB_SOCK_EINTR) {
            continue;
        }
        return -1;
    }
}

static int xb_set_nonblocking(xb_sock_t fd) {
#ifdef _WIN32
    u_long mode = 1;
    return ioctlsocket(fd, FIONBIO, &mode) == 0 ? 0 : -1;
#else
    int flags = fcntl(fd, F_GETFL, 0);
    if (flags < 0) {
        return -1;
    }
    return fcntl(fd, F_SETFL, flags | O_NONBLOCK);
#endif
}

#ifdef _WIN32
/* select() is reliable for non-blocking connect() on all supported Windows
 * versions; WSAPoll has a documented pre-2004 stalling bug for this case. */
static int xb_connect_wait_win(xb_sock_t s, xb_sock_t wake_fd, uint64_t deadline_ms) {
    for (;;) {
        if (xb_sock_valid(wake_fd) && atomic_load(&g_stop_atomic)) {
            return XB_ERR_SHUTDOWN;
        }
        uint64_t now = 0;
        if (!xb_now_ms(&now) || now >= deadline_ms) {
            return 0;
        }
        uint64_t rem = deadline_ms - now;
        if (rem > 1000u) {
            rem = 1000u;
        }
        struct timeval tv;
        tv.tv_sec = (long)(rem / 1000u);
        tv.tv_usec = (long)((rem % 1000u) * 1000u);
        fd_set wfds;
        fd_set efds;
        fd_set rfds;
        FD_ZERO(&wfds);
        FD_ZERO(&efds);
        FD_ZERO(&rfds);
        FD_SET(s, &wfds);
        FD_SET(s, &efds);
        if (xb_sock_valid(wake_fd)) {
            FD_SET(wake_fd, &rfds);
        }
        int r = select(0, xb_sock_valid(wake_fd) ? &rfds : NULL,
                       &wfds, &efds, &tv);
        if (r == SOCKET_ERROR) {
            int err = (int)WSAGetLastError();
            if (err == WSAEINTR) {
                continue;
            }
            return -1;
        }
        if (r == 0) {
            continue;
        }
        if (xb_sock_valid(wake_fd) && FD_ISSET(wake_fd, &rfds)) {
            xb_drain_wake_fd(wake_fd);
            if (atomic_load(&g_stop_atomic)) {
                return XB_ERR_SHUTDOWN;
            }
        }
        if (FD_ISSET(s, &wfds) || FD_ISSET(s, &efds)) {
            return 1;
        }
    }
}
#endif

static int xb_tcp_connect_addrs(const XbResolvedAddrs *addrs, xb_sock_t wake_fd,
                                uint64_t connect_deadline_ms, xb_sock_t *out_fd) {
    *out_fd = XB_SOCK_INVALID;
    for (size_t i = 0u; i < addrs->count; i++) {
        if (xb_sock_valid(wake_fd) && atomic_load(&g_stop_atomic)) {
            return XB_ERR_SHUTDOWN;
        }
        uint64_t now = 0;
        if (!xb_now_ms(&now) || now >= connect_deadline_ms) {
            return XB_ERR_CONNECT;
        }
        const struct sockaddr *sa = (const struct sockaddr *)&addrs->addrs[i];
#ifdef _WIN32
        xb_sock_t s = socket(sa->sa_family, SOCK_STREAM, IPPROTO_TCP);
#else
        xb_sock_t s = socket(sa->sa_family, SOCK_STREAM | SOCK_CLOEXEC, IPPROTO_TCP);
#endif
        if (s == XB_SOCK_INVALID) {
            continue;
        }
        if (xb_set_nonblocking(s) != 0) {
            xb_sock_close(s);
            continue;
        }
#ifdef _WIN32
        int r = connect(s, sa, (int)addrs->lens[i]);
#else
        int r = connect(s, sa, (socklen_t)addrs->lens[i]);
#endif
        if (r == 0) {
            *out_fd = s;
            return 0;
        }
#ifdef _WIN32
        int cerr = (int)WSAGetLastError();
        if (cerr == WSAEWOULDBLOCK || cerr == WSAEINPROGRESS) {
            int w = xb_connect_wait_win(s, wake_fd, connect_deadline_ms);
#else
        if (errno == EINPROGRESS) {
            int w = xb_poll_fd(s, XB_POLLOUT, wake_fd, connect_deadline_ms);
#endif
            if (w == XB_ERR_SHUTDOWN) {
                xb_sock_close(s);
                return XB_ERR_SHUTDOWN;
            }
            if (w > 0) {
                int soerr = 0;
                xb_sockopt_len_t slen = (xb_sockopt_len_t)sizeof(soerr);
                if (getsockopt(s, SOL_SOCKET, SO_ERROR, (char *)&soerr, &slen) == 0 && soerr == 0) {
                    *out_fd = s;
                    return 0;
                }
            }
        }
        xb_sock_close(s);
    }
    return XB_ERR_CONNECT;
}

static int xb_configure_trust_store(SSL_CTX *ctx) {
    const char *cert_file = getenv("SSL_CERT_FILE");
    if (cert_file != NULL && cert_file[0] != '\0') {
        /* Explicit SSL_CERT_FILE: strict load, fail closed, zero fallback. */
        if (SSL_CTX_load_verify_file(ctx, cert_file) != 1) {
            ERR_clear_error();
            return 0;
        }
        X509_STORE *store = SSL_CTX_get_cert_store(ctx);
        if (!store) {
            ERR_clear_error();
            return 0;
        }
        STACK_OF(X509_OBJECT) *objs = X509_STORE_get0_objects(store);
        int cert_count = 0;
        if (objs) {
            int n = sk_X509_OBJECT_num(objs);
            for (int i = 0; i < n; i++) {
                const X509_OBJECT *obj = sk_X509_OBJECT_value(objs, i);
                if (obj && X509_OBJECT_get_type(obj) == X509_LU_X509) {
                    cert_count++;
                }
            }
        }
        if (cert_count == 0) {
            ERR_clear_error();
            return 0;
        }
        return 1;
    }
#ifdef _WIN32
    {
        X509_STORE *store = SSL_CTX_get_cert_store(ctx);
        if (!store) {
            ERR_clear_error();
            return 0;
        }
        HCERTSTORE hstore = CertOpenStore(
            CERT_STORE_PROV_SYSTEM_A, 0, 0,
            CERT_SYSTEM_STORE_CURRENT_USER |
                CERT_STORE_OPEN_EXISTING_FLAG |
                CERT_STORE_READONLY_FLAG,
            (const void *)"ROOT");
        if (!hstore) {
            ERR_clear_error();
            return 0;
        }
        int added = 0;
        PCCERT_CONTEXT cert = NULL;
        while ((cert = CertEnumCertificatesInStore(hstore, cert)) != NULL) {
            int server_auth_ok = 1;
            DWORD cb_usage = 0;
            if (!CertGetEnhancedKeyUsage(cert, 0, NULL, &cb_usage)) {
                DWORD err = GetLastError();
                if (err != (DWORD)CRYPT_E_NOT_FOUND) {
                    continue;
                }
                /* CRYPT_E_NOT_FOUND: no EKU restriction, all usages allowed. */
            } else if (cb_usage > 0) {
                CERT_ENHKEY_USAGE *usage =
                    (CERT_ENHKEY_USAGE *)LocalAlloc(LPTR, cb_usage);
                if (!usage) {
                    continue;
                }
                SetLastError(0);
                if (!CertGetEnhancedKeyUsage(cert, 0, usage, &cb_usage)) {
                    (void)LocalFree(usage);
                    continue;
                }
                if (usage->cUsageIdentifier == 0) {
                    /* Per MSDN: cUsageIdentifier == 0 means all usages ONLY when
                     * GetLastError() == CRYPT_E_NOT_FOUND; ERROR_SUCCESS means
                     * the certificate has no valid usages (explicitly disabled). */
                    server_auth_ok = (GetLastError() == (DWORD)CRYPT_E_NOT_FOUND);
                } else {
                    server_auth_ok = 0;
                    for (DWORD i = 0; i < usage->cUsageIdentifier; i++) {
                        const char *oid = usage->rgpszUsageIdentifier[i];
                        if (oid && strcmp(oid, szOID_PKIX_KP_SERVER_AUTH) == 0) {
                            server_auth_ok = 1;
                            break;
                        }
                    }
                }
                (void)LocalFree(usage);
            }
            if (!server_auth_ok) {
                continue;
            }
            const unsigned char *der = cert->pbCertEncoded;
            X509 *x509 = d2i_X509(NULL, &der, (long)cert->cbCertEncoded);
            if (!x509) {
                ERR_clear_error();
                continue;
            }
            if (X509_STORE_add_cert(store, x509) == 1) {
                added++;
            } else {
                ERR_clear_error();
            }
            X509_free(x509);
        }
        (void)CertCloseStore(hstore, 0);
        ERR_clear_error();
        return added > 0 ? 1 : 0;
    }
#else
    if (SSL_CTX_set_default_verify_paths(ctx) != 1) {
        ERR_clear_error();
        return 0;
    }
    return 1;
#endif
}

static int xb_ssl_connect_wait(SSL *ssl, xb_sock_t fd, xb_sock_t wake_fd, uint64_t hs_deadline_ms) {
    for (;;) {
        if (xb_sock_valid(wake_fd) && atomic_load(&g_stop_atomic)) {
            return XB_ERR_SHUTDOWN;
        }
        int r = SSL_connect(ssl);
        if (r == 1) {
            return 0;
        }
        int e = SSL_get_error(ssl, r);
        short ev;
        if (e == SSL_ERROR_WANT_READ) {
            ev = XB_POLLIN;
        } else if (e == SSL_ERROR_WANT_WRITE) {
            ev = XB_POLLOUT;
        } else {
            ERR_clear_error();
            return XB_ERR_TLS;
        }
        int w = xb_poll_fd(fd, ev, wake_fd, hs_deadline_ms);
        if (w == XB_ERR_SHUTDOWN) {
            return XB_ERR_SHUTDOWN;
        }
        if (w <= 0) {
            return XB_ERR_TLS;
        }
    }
}

static int xb_connect_tls(const char *logical_host, uint16_t loopback_port,
                          xb_sock_t wake_fd, uint64_t overall_deadline_ms,
                          SSL_CTX **out_ctx, SSL **out_ssl, xb_sock_t *out_fd,
                          const char **err_msg) {
    *out_ctx = NULL;
    *out_ssl = NULL;
    *out_fd = XB_SOCK_INVALID;

    SSL_CTX *ctx = SSL_CTX_new(TLS_client_method());
    if (!ctx) {
        *err_msg = "tls context init failed";
        return XB_ERR_TLS;
    }
    if (SSL_CTX_set_min_proto_version(ctx, TLS1_2_VERSION) != 1 ||
        SSL_CTX_set_max_proto_version(ctx, TLS1_3_VERSION) != 1) {
        ERR_clear_error();
        SSL_CTX_free(ctx);
        *err_msg = "tls version config failed";
        return XB_ERR_TLS;
    }
    (void)SSL_CTX_set_options(ctx, SSL_OP_NO_COMPRESSION);
    SSL_CTX_set_verify(ctx, SSL_VERIFY_PEER, NULL);
    if (!xb_configure_trust_store(ctx)) {
        SSL_CTX_free(ctx);
        *err_msg = "trust store load failed";
        return XB_ERR_TRUST;
    }

    XbResolvedAddrs addrs;
    memset(&addrs, 0, sizeof(addrs));
    if (loopback_port > 0u) {
        /* Validated Discord-only loopback override: never invokes DNS. */
        struct sockaddr_in sin;
        memset(&sin, 0, sizeof(sin));
        sin.sin_family = AF_INET;
        sin.sin_port = htons(loopback_port);
        if (inet_pton(AF_INET, "127.0.0.1", &sin.sin_addr) != 1) {
            SSL_CTX_free(ctx);
            *err_msg = "loopback address error";
            return XB_ERR_CONNECT;
        }
        memcpy(&addrs.addrs[0], &sin, sizeof(sin));
        addrs.lens[0] = (xb_sockopt_len_t)sizeof(sin);
        addrs.count = 1u;
    } else {
        uint64_t now = 0;
        if (!xb_now_ms(&now) || now >= overall_deadline_ms) {
            SSL_CTX_free(ctx);
            *err_msg = "request deadline exceeded";
            return XB_ERR_DNS;
        }
        uint64_t dns_deadline = xb_min_u64(overall_deadline_ms,
                                           xb_deadline_after(now, XB_DNS_TIMEOUT_MS));
        int wake_on_stop = xb_sock_valid(wake_fd);
        int drc = xb_resolve_bounded(logical_host, 443u, dns_deadline, wake_on_stop, &addrs);
        if (drc != 0) {
            SSL_CTX_free(ctx);
            *err_msg = (drc == XB_ERR_SHUTDOWN) ? "request aborted" : "dns resolution failed";
            return drc;
        }
    }

    uint64_t now = 0;
    if (!xb_now_ms(&now) || now >= overall_deadline_ms) {
        SSL_CTX_free(ctx);
        *err_msg = "request deadline exceeded";
        return XB_ERR_CONNECT;
    }
    uint64_t connect_deadline = xb_min_u64(overall_deadline_ms,
                                           xb_deadline_after(now, XB_CONNECT_TIMEOUT_MS));
    xb_sock_t fd = XB_SOCK_INVALID;
    int crc = xb_tcp_connect_addrs(&addrs, wake_fd, connect_deadline, &fd);
    if (crc != 0 || !xb_sock_valid(fd)) {
        SSL_CTX_free(ctx);
        *err_msg = (crc == XB_ERR_SHUTDOWN) ? "request aborted" : "tcp connect failed";
        return (crc == XB_ERR_SHUTDOWN) ? XB_ERR_SHUTDOWN : XB_ERR_CONNECT;
    }

    SSL *ssl = SSL_new(ctx);
    if (!ssl) {
        ERR_clear_error();
        xb_sock_close(fd);
        SSL_CTX_free(ctx);
        *err_msg = "tls session init failed";
        return XB_ERR_TLS;
    }
    if ((uintptr_t)fd > (uintptr_t)INT_MAX) {
        ERR_clear_error();
        SSL_free(ssl);
        xb_sock_close(fd);
        SSL_CTX_free(ctx);
        *err_msg = "tls fd out of range";
        return XB_ERR_TLS;
    }
    if (SSL_set_fd(ssl, (int)(intptr_t)fd) != 1) {
        ERR_clear_error();
        SSL_free(ssl);
        xb_sock_close(fd);
        SSL_CTX_free(ctx);
        *err_msg = "tls fd attach failed";
        return XB_ERR_TLS;
    }
    SSL_set_hostflags(ssl, X509_CHECK_FLAG_NO_PARTIAL_WILDCARDS);
    if (SSL_set_tlsext_host_name(ssl, logical_host) != 1 ||
        SSL_set1_host(ssl, logical_host) != 1) {
        ERR_clear_error();
        SSL_free(ssl);
        xb_sock_close(fd);
        SSL_CTX_free(ctx);
        *err_msg = "tls host verification setup failed";
        return XB_ERR_TLS;
    }

    if (!xb_now_ms(&now) || now >= overall_deadline_ms) {
        SSL_free(ssl);
        xb_sock_close(fd);
        SSL_CTX_free(ctx);
        *err_msg = "tls handshake deadline exceeded";
        return XB_ERR_TLS;
    }
    uint64_t hs_deadline = xb_min_u64(overall_deadline_ms,
                                      xb_deadline_after(now, XB_HANDSHAKE_TIMEOUT_MS));
    int hrc = xb_ssl_connect_wait(ssl, fd, wake_fd, hs_deadline);
    if (hrc != 0) {
        SSL_free(ssl);
        xb_sock_close(fd);
        SSL_CTX_free(ctx);
        *err_msg = (hrc == XB_ERR_SHUTDOWN) ? "request aborted" : "tls handshake or verify failed";
        return hrc;
    }
    if (SSL_get_verify_result(ssl) != X509_V_OK) {
        ERR_clear_error();
        SSL_free(ssl);
        xb_sock_close(fd);
        SSL_CTX_free(ctx);
        *err_msg = "tls certificate verification failed";
        return XB_ERR_TLS;
    }
    X509 *peer = SSL_get1_peer_certificate(ssl);
    if (!peer) {
        ERR_clear_error();
        SSL_free(ssl);
        xb_sock_close(fd);
        SSL_CTX_free(ctx);
        *err_msg = "missing peer certificate";
        return XB_ERR_TLS;
    }
    X509_free(peer);

    *out_ctx = ctx;
    *out_ssl = ssl;
    *out_fd = fd;
    return 0;
}

static int xb_ssl_write_all(SSL *ssl, xb_sock_t fd, xb_sock_t wake_fd,
                            uint64_t overall_deadline_ms,
                            const uint8_t *buf, size_t len) {
    size_t off = 0u;
    uint64_t idle_deadline = 0u;
    if (!xb_refresh_idle_deadline(overall_deadline_ms, &idle_deadline)) {
        return XB_ERR_IO;
    }
    while (off < len) {
        if (xb_sock_valid(wake_fd) && atomic_load(&g_stop_atomic)) {
            return XB_ERR_SHUTDOWN;
        }
        size_t chunk = len - off;
        if (chunk > 16384u) {
            chunk = 16384u;
        }
        int r = SSL_write(ssl, buf + off, (int)chunk);
        if (r > 0) {
            off += (size_t)r;
            if (off < len && !xb_refresh_idle_deadline(overall_deadline_ms, &idle_deadline)) {
                return XB_ERR_IO;
            }
            continue;
        }
        int e = SSL_get_error(ssl, r);
        short ev;
        if (e == SSL_ERROR_WANT_READ) {
            ev = XB_POLLIN;
        } else if (e == SSL_ERROR_WANT_WRITE) {
            ev = XB_POLLOUT;
        } else {
            ERR_clear_error();
            return XB_ERR_IO;
        }
        int w = xb_poll_fd(fd, ev, wake_fd, idle_deadline);
        if (w == XB_ERR_SHUTDOWN) {
            return XB_ERR_SHUTDOWN;
        }
        if (w <= 0) {
            return XB_ERR_IO;
        }
    }
    return 0;
}

/* ------------------------------------------------------------------------- */
/* Buffered TLS reader and strict HTTP/1.1 parser                            */
/* ------------------------------------------------------------------------- */

typedef struct XbReader {
    SSL *ssl;
    xb_sock_t fd;
    xb_sock_t wake_fd;
    uint64_t overall_deadline_ms;
    const uint8_t *init;
    size_t init_len;
    size_t init_pos;
    uint8_t buf[16384];
    size_t pos;
    size_t len;
} XbReader;

/* Returns 1 with bytes available, 0 on clean TLS close_notify EOF,
 * or negative XB_ERR_* code on error/timeout/shutdown. */
static int xb_reader_fill(XbReader *r) {
    uint64_t idle_deadline = 0u;
    if (!xb_refresh_idle_deadline(r->overall_deadline_ms, &idle_deadline)) {
        return XB_ERR_IO;
    }
    for (;;) {
        if (xb_sock_valid(r->wake_fd) && atomic_load(&g_stop_atomic)) {
            return XB_ERR_SHUTDOWN;
        }
        int n = SSL_read(r->ssl, r->buf, (int)sizeof(r->buf));
        if (n > 0) {
            r->pos = 0u;
            r->len = (size_t)n;
            return 1;
        }
        int e = SSL_get_error(r->ssl, n);
        if (e == SSL_ERROR_ZERO_RETURN) {
            return 0;
        }
        short ev;
        if (e == SSL_ERROR_WANT_READ) {
            ev = XB_POLLIN;
        } else if (e == SSL_ERROR_WANT_WRITE) {
            ev = XB_POLLOUT;
        } else {
            ERR_clear_error();
            return XB_ERR_IO;
        }
        int w = xb_poll_fd(r->fd, ev, r->wake_fd, idle_deadline);
        if (w == XB_ERR_SHUTDOWN) {
            return XB_ERR_SHUTDOWN;
        }
        if (w <= 0) {
            return XB_ERR_IO;
        }
    }
}

/* Reads up to max_n bytes (>= 1).  Returns >0 bytes read, 0 clean EOF,
 * or negative XB_ERR_*. */
static int64_t xb_reader_read_some(XbReader *r, uint8_t *dst, size_t max_n) {
    if (max_n == 0u) {
        return 0;
    }
    if (r->init_pos < r->init_len) {
        size_t take = r->init_len - r->init_pos;
        if (take > max_n) {
            take = max_n;
        }
        memcpy(dst, r->init + r->init_pos, take);
        r->init_pos += take;
        return (int64_t)take;
    }
    if (r->pos < r->len) {
        size_t take = r->len - r->pos;
        if (take > max_n) {
            take = max_n;
        }
        memcpy(dst, r->buf + r->pos, take);
        r->pos += take;
        return (int64_t)take;
    }
    int f = xb_reader_fill(r);
    if (f <= 0) {
        return (int64_t)f;
    }
    size_t take = r->len - r->pos;
    if (take > max_n) {
        take = max_n;
    }
    memcpy(dst, r->buf + r->pos, take);
    r->pos += take;
    return (int64_t)take;
}

/* Reads exact n bytes.  Returns 1 ok, 0 EOF before n bytes, or negative XB_ERR_*. */
static int xb_reader_read_exact(XbReader *r, uint8_t *dst, size_t n) {
    size_t done = 0u;
    while (done < n) {
        int64_t got = xb_reader_read_some(r, dst + done, n - done);
        if (got <= 0) {
            return (int)got;
        }
        done += (size_t)got;
    }
    return 1;
}

/* Reads exact n bytes and discards them using a stack buffer. */
static int xb_reader_discard_exact(XbReader *r, size_t n) {
    uint8_t scratch[4096];
    size_t done = 0u;
    while (done < n) {
        size_t want = n - done;
        if (want > sizeof(scratch)) {
            want = sizeof(scratch);
        }
        int64_t got = xb_reader_read_some(r, scratch, want);
        if (got <= 0) {
            return (int)got;
        }
        done += (size_t)got;
    }
    return 1;
}

/* Reads one strict CRLF-terminated ASCII/HTAB line (without CRLF).
 * Returns line length (>= 0) or negative XB_ERR_*. */
static int64_t xb_reader_line_crlf(XbReader *r, char *dst, size_t cap) {
    if (cap == 0u) {
        return XB_ERR_HTTP;
    }
    size_t n = 0u;
    for (;;) {
        uint8_t c = 0u;
        int got = xb_reader_read_exact(r, &c, 1u);
        if (got == 0) {
            return XB_ERR_HTTP;
        }
        if (got < 0) {
            return got;
        }
        if (c == '\r') {
            uint8_t lf = 0u;
            int got2 = xb_reader_read_exact(r, &lf, 1u);
            if (got2 == 0) {
                return XB_ERR_HTTP;
            }
            if (got2 < 0) {
                return got2;
            }
            if (lf != '\n') {
                return XB_ERR_HTTP;
            }
            dst[n] = '\0';
            return (int64_t)n;
        }
        if (c == '\n') {
            return XB_ERR_HTTP;
        }
        if ((c < 0x20u && c != '\t') || c > 0x7eu || n + 1u >= cap) {
            return XB_ERR_HTTP;
        }
        dst[n++] = (char)c;
    }
}

static int xb_is_tchar(uint8_t c) {
    if ((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9')) {
        return 1;
    }
    switch (c) {
    case '!': case '#': case '$': case '%': case '&': case '\'':
    case '*': case '+': case '-': case '.': case '^': case '_':
    case '`': case '|': case '~':
        return 1;
    default:
        return 0;
    }
}

static int xb_parse_decimal_u64_slice(const uint8_t *s, size_t len, uint64_t *out) {
    if (!s || len == 0u) {
        return 0;
    }
    uint64_t v = 0u;
    for (size_t i = 0u; i < len; i++) {
        uint8_t c = s[i];
        if (c < '0' || c > '9') {
            return 0;
        }
        uint64_t d = (uint64_t)(c - '0');
        if (v > (UINT64_MAX - d) / 10u) {
            return 0;
        }
        v = v * 10u + d;
    }
    *out = v;
    return 1;
}

static int xb_parse_hex_u64_slice(const char *s, size_t len, uint64_t *out) {
    if (!s || len == 0u || len > 16u) {
        return 0;
    }
    uint64_t v = 0u;
    for (size_t i = 0u; i < len; i++) {
        char c = s[i];
        uint64_t d;
        if (c >= '0' && c <= '9') {
            d = (uint64_t)(c - '0');
        } else if (c >= 'a' && c <= 'f') {
            d = (uint64_t)(c - 'a' + 10);
        } else if (c >= 'A' && c <= 'F') {
            d = (uint64_t)(c - 'A' + 10);
        } else {
            return 0;
        }
        if (v > (UINT64_MAX - d) / 16u) {
            return 0;
        }
        v = v * 16u + d;
    }
    *out = v;
    return 1;
}

typedef struct XbHttpHead {
    int status;
    int chunked;
    int have_cl;
    uint64_t content_len;
    size_t hdr_len;
    size_t header_end;
} XbHttpHead;

static int xb_http_read_headers(SSL *ssl, xb_sock_t fd, xb_sock_t wake_fd,
                                uint64_t overall_deadline_ms,
                                uint8_t *hdr, XbHttpHead *out) {
    memset(out, 0, sizeof(*out));
    size_t hdr_len = 0u;
    uint64_t idle_deadline = 0u;
    if (!xb_refresh_idle_deadline(overall_deadline_ms, &idle_deadline)) {
        return XB_ERR_IO;
    }

    for (int interim = 0; interim <= XB_MAX_INTERIM_RESP; interim++) {
        size_t header_end = 0u;
        int have_end = 0;
        size_t scan_from = 0u;
        while (!have_end) {
            for (size_t i = scan_from; i + 3u < hdr_len; i++) {
                if (hdr[i] == '\r' && hdr[i + 1u] == '\n' &&
                    hdr[i + 2u] == '\r' && hdr[i + 3u] == '\n') {
                    header_end = i + 4u;
                    have_end = 1;
                    break;
                }
            }
            if (have_end) {
                break;
            }
            if (hdr_len >= 3u) {
                scan_from = hdr_len - 3u;
            }
            if (hdr_len >= XB_MAX_HTTP_HEADER) {
                return XB_ERR_HTTP;
            }
            if (xb_sock_valid(wake_fd) && atomic_load(&g_stop_atomic)) {
                return XB_ERR_SHUTDOWN;
            }
            size_t want = XB_MAX_HTTP_HEADER - hdr_len;
            if (want > 4096u) {
                want = 4096u;
            }
            int n = SSL_read(ssl, hdr + hdr_len, (int)want);
            if (n > 0) {
                hdr_len += (size_t)n;
                if (!xb_refresh_idle_deadline(overall_deadline_ms, &idle_deadline)) {
                    return XB_ERR_IO;
                }
                continue;
            }
            int e = SSL_get_error(ssl, n);
            if (e == SSL_ERROR_ZERO_RETURN) {
                return XB_ERR_HTTP;
            }
            short ev;
            if (e == SSL_ERROR_WANT_READ) {
                ev = XB_POLLIN;
            } else if (e == SSL_ERROR_WANT_WRITE) {
                ev = XB_POLLOUT;
            } else {
                ERR_clear_error();
                return XB_ERR_IO;
            }
            int w = xb_poll_fd(fd, ev, wake_fd, idle_deadline);
            if (w == XB_ERR_SHUTDOWN) {
                return XB_ERR_SHUTDOWN;
            }
            if (w <= 0) {
                return XB_ERR_IO;
            }
        }

        if (header_end < 16u) {
            return XB_ERR_HTTP;
        }
        /* Find status line CRLF */
        size_t line_end = 0u;
        int found_crlf = 0;
        for (size_t i = 0u; i + 1u < header_end; i++) {
            if (hdr[i] == '\r' && hdr[i + 1u] == '\n') {
                line_end = i;
                found_crlf = 1;
                break;
            }
            if (hdr[i] == '\r' || hdr[i] == '\n') {
                return XB_ERR_HTTP;
            }
        }
        if (!found_crlf || line_end < 12u) {
            return XB_ERR_HTTP;
        }
        if (memcmp(hdr, "HTTP/1.", 7u) != 0 ||
            (hdr[7] != '0' && hdr[7] != '1') ||
            hdr[8] != ' ') {
            return XB_ERR_HTTP;
        }
        if (hdr[9] < '0' || hdr[9] > '9' ||
            hdr[10] < '0' || hdr[10] > '9' ||
            hdr[11] < '0' || hdr[11] > '9') {
            return XB_ERR_HTTP;
        }
        int status = (hdr[9] - '0') * 100 + (hdr[10] - '0') * 10 + (hdr[11] - '0');
        if (status < 100 || status > 599) {
            return XB_ERR_HTTP;
        }
        if (line_end > 12u) {
            if (hdr[12] != ' ') {
                return XB_ERR_HTTP;
            }
            for (size_t i = 13u; i < line_end; i++) {
                uint8_t c = hdr[i];
                if ((c < 0x20u && c != '\t') || c > 0x7eu) {
                    return XB_ERR_HTTP;
                }
            }
        }

        int have_te = 0;
        int have_cl = 0;
        uint64_t content_len = 0u;
        size_t pos = line_end + 2u;
        size_t headers_end = header_end - 2u;
        size_t header_count = 0u;

        while (pos < headers_end) {
            size_t eol = pos;
            while (eol + 1u < header_end && !(hdr[eol] == '\r' && hdr[eol + 1u] == '\n')) {
                if (hdr[eol] == '\r' || hdr[eol] == '\n') {
                    return XB_ERR_HTTP;
                }
                eol++;
            }
            if (eol + 1u >= header_end) {
                return XB_ERR_HTTP;
            }
            size_t llen = eol - pos;
            if (llen == 0u || ++header_count > XB_MAX_HTTP_HEADERS) {
                return XB_ERR_HTTP;
            }
            const uint8_t *line = hdr + pos;
            size_t colon = llen;
            for (size_t i = 0u; i < llen; i++) {
                if (line[i] == ':') {
                    colon = i;
                    break;
                }
            }
            if (colon == 0u || colon == llen) {
                return XB_ERR_HTTP;
            }
            for (size_t i = 0u; i < colon; i++) {
                if (!xb_is_tchar(line[i])) {
                    return XB_ERR_HTTP;
                }
            }
            size_t vs = colon + 1u;
            while (vs < llen && (line[vs] == ' ' || line[vs] == '\t')) {
                vs++;
            }
            size_t ve = llen;
            while (ve > vs && (line[ve - 1u] == ' ' || line[ve - 1u] == '\t')) {
                ve--;
            }
            for (size_t i = vs; i < ve; i++) {
                uint8_t c = line[i];
                if ((c < 0x20u && c != '\t') || c > 0x7eu) {
                    return XB_ERR_HTTP;
                }
            }
            size_t vlen = ve - vs;
            if (colon == 14u && xb_strncasecmp((const char *)line, "content-length", 14u) == 0) {
                uint64_t v = 0u;
                if (!xb_parse_decimal_u64_slice(line + vs, vlen, &v)) {
                    return XB_ERR_HTTP;
                }
                if (have_cl && v != content_len) {
                    return XB_ERR_HTTP;
                }
                have_cl = 1;
                content_len = v;
            } else if (colon == 17u && xb_strncasecmp((const char *)line, "transfer-encoding", 17u) == 0) {
                /* Strict RFC 9112: reject duplicate or stacked transfer codings. */
                if (have_te) {
                    return XB_ERR_HTTP;
                }
                if (vlen != 7u || xb_strncasecmp((const char *)(line + vs), "chunked", 7u) != 0) {
                    return XB_ERR_HTTP;
                }
                have_te = 1;
            }
            pos = eol + 2u;
        }
        if (pos != headers_end) {
            return XB_ERR_HTTP;
        }
        if (have_te && have_cl) {
            return XB_ERR_HTTP;
        }

        if (status >= 100 && status < 200) {
            if (status == 101 || have_te || have_cl || interim == XB_MAX_INTERIM_RESP) {
                return XB_ERR_HTTP;
            }
            size_t rem = hdr_len - header_end;
            if (rem > 0u) {
                memmove(hdr, hdr + header_end, rem);
            }
            hdr_len = rem;
            continue;
        }

        out->status = status;
        out->chunked = have_te;
        out->have_cl = have_cl;
        out->content_len = content_len;
        out->hdr_len = hdr_len;
        out->header_end = header_end;
        return 0;
    }
    return XB_ERR_HTTP;
}

static int xb_buf_reserve(uint8_t **buf, size_t *cap, size_t need, size_t limit) {
    if (need > limit) {
        return XB_ERR_HTTP;
    }
    if (need <= *cap) {
        return 0;
    }
    size_t new_cap = (*cap == 0u) ? XB_GET_INIT_CAP : *cap;
    if (new_cap > limit) {
        new_cap = limit;
    }
    while (new_cap < need) {
        if (new_cap >= limit || new_cap > SIZE_MAX / 2u) {
            new_cap = limit;
            break;
        }
        new_cap *= 2u;
    }
    if (new_cap > limit) {
        new_cap = limit;
    }
    if (new_cap < need) {
        return XB_ERR_HTTP;
    }
    uint8_t *next = (*buf == NULL)
        ? (uint8_t *)malloc(new_cap)
        : (uint8_t *)realloc(*buf, new_cap);
    if (!next) {
        return XB_ERR_INVALID;
    }
    *buf = next;
    *cap = new_cap;
    return 0;
}

/* Reads HTTP response body (accumulate into *out_buf when accumulate != 0,
 * otherwise drain and discard with zero heap allocation). */
static int xb_http_read_body(XbReader *r, const XbHttpHead *head,
                             size_t limit, int accumulate,
                             uint8_t **out_buf, size_t *out_len) {
    *out_len = 0u;
    if (out_buf) {
        *out_buf = NULL;
    }
    if (head->status == 204 || head->status == 304) {
        return 0;
    }

    uint8_t *buf = NULL;
    size_t cap = 0u;
    size_t total = 0u;
    int rc = 0;

    if (head->chunked) {
        for (;;) {
            char line[XB_MAX_CHUNK_LINE];
            int64_t ll = xb_reader_line_crlf(r, line, sizeof(line));
            if (ll < 0) {
                rc = (int)ll;
                goto fail;
            }
            const char *p = line;
            const char *end = line + (size_t)ll;
            const char *semi = (const char *)memchr(p, ';', (size_t)(end - p));
            const char *hex_end = semi ? semi : end;
            while (hex_end > p && (hex_end[-1] == ' ' || hex_end[-1] == '\t')) {
                hex_end--;
            }
            uint64_t chunk = 0u;
            if (!xb_parse_hex_u64_slice(p, (size_t)(hex_end - p), &chunk)) {
                rc = XB_ERR_HTTP;
                goto fail;
            }
            if (chunk == 0u) {
                size_t trailer_total = 0u;
                size_t trailer_lines = 0u;
                for (;;) {
                    char tline[XB_MAX_CHUNK_LINE];
                    int64_t tl = xb_reader_line_crlf(r, tline, sizeof(tline));
                    if (tl < 0) {
                        rc = (int)tl;
                        goto fail;
                    }
                    if (tl == 0) {
                        break;
                    }
                    trailer_total += (size_t)tl;
                    if (++trailer_lines > XB_MAX_TRAILER_LINES || trailer_total > XB_MAX_TRAILERS) {
                        rc = XB_ERR_HTTP;
                        goto fail;
                    }
                }
                break;
            }
            if (chunk > (uint64_t)(limit - total)) {
                rc = XB_ERR_HTTP;
                goto fail;
            }
            if (accumulate) {
                rc = xb_buf_reserve(&buf, &cap, total + (size_t)chunk, limit);
                if (rc != 0) {
                    goto fail;
                }
                int rr = xb_reader_read_exact(r, buf + total, (size_t)chunk);
                if (rr <= 0) {
                    rc = (rr == 0) ? XB_ERR_HTTP : rr;
                    goto fail;
                }
            } else {
                int rr = xb_reader_discard_exact(r, (size_t)chunk);
                if (rr <= 0) {
                    rc = (rr == 0) ? XB_ERR_HTTP : rr;
                    goto fail;
                }
            }
            total += (size_t)chunk;
            uint8_t crlf[2];
            int cr = xb_reader_read_exact(r, crlf, 2u);
            if (cr <= 0 || crlf[0] != '\r' || crlf[1] != '\n') {
                rc = (cr < 0) ? cr : XB_ERR_HTTP;
                goto fail;
            }
        }
    } else if (head->have_cl) {
        if (head->content_len > (uint64_t)limit) {
            rc = XB_ERR_HTTP;
            goto fail;
        }
        size_t need = (size_t)head->content_len;
        if (need > 0u) {
            if (accumulate) {
                buf = (uint8_t *)malloc(need);
                if (!buf) {
                    rc = XB_ERR_INVALID;
                    goto fail;
                }
                cap = need;
                int rr = xb_reader_read_exact(r, buf, need);
                if (rr <= 0) {
                    rc = (rr == 0) ? XB_ERR_HTTP : rr;
                    goto fail;
                }
            } else {
                int rr = xb_reader_discard_exact(r, need);
                if (rr <= 0) {
                    rc = (rr == 0) ? XB_ERR_HTTP : rr;
                    goto fail;
                }
            }
            total = need;
        }
    } else {
        /* Close-delimited body: require clean TLS close_notify EOF. */
        uint8_t scratch[4096];
        for (;;) {
            if (total == limit) {
                uint8_t extra = 0u;
                int64_t got = xb_reader_read_some(r, &extra, 1u);
                if (got == 0) {
                    break;
                }
                rc = (got < 0) ? (int)got : XB_ERR_HTTP;
                goto fail;
            }
            size_t avail = limit - total;
            if (accumulate) {
                size_t want = avail;
                if (want > 16384u) {
                    want = 16384u;
                }
                rc = xb_buf_reserve(&buf, &cap, total + want, limit);
                if (rc != 0) {
                    goto fail;
                }
                int64_t got = xb_reader_read_some(r, buf + total, want);
                if (got == 0) {
                    break;
                }
                if (got < 0) {
                    rc = (int)got;
                    goto fail;
                }
                total += (size_t)got;
            } else {
                size_t want = avail;
                if (want > sizeof(scratch)) {
                    want = sizeof(scratch);
                }
                int64_t got = xb_reader_read_some(r, scratch, want);
                if (got == 0) {
                    break;
                }
                if (got < 0) {
                    rc = (int)got;
                    goto fail;
                }
                total += (size_t)got;
            }
        }
    }

    if (accumulate && out_buf) {
        *out_buf = buf;
    } else {
        free(buf);
    }
    *out_len = total;
    return 0;

fail:
    free(buf);
    return rc;
}

/* ------------------------------------------------------------------------- */
/* Synchronous HTTPS GET (allowlisted Mojang endpoints only)                 */
/* ------------------------------------------------------------------------- */

static uint64_t xb_get_endpoint(const char *host, const char *path, size_t path_len,
                                uint64_t limit, uint64_t timeout_ms, int *status_out,
                                uint8_t *err_out, size_t err_cap);

uint64_t xb_http_tls_get_begin(const uint8_t *url, size_t url_len,
                               uint64_t limit,
                               uint8_t *err_out, size_t err_cap) {
    char host[64];
    char path[XB_MAX_PATH + 1u];
    size_t path_len = 0u;
    if (!xb_parse_url(url, url_len, XB_MODE_GET, host, path, &path_len)) {
        xb_write_err(err_out, err_cap, "url rejected by get allowlist");
        return 0u;
    }
    return xb_get_endpoint(host, path, path_len, limit, XB_GET_DEADLINE_MS, NULL, err_out, err_cap);
}

/* Only the existing manifest allowlist and the fixed session endpoint below
 * can reach this routine. There is no redirect or caller-supplied authority. */
static uint64_t xb_get_endpoint(const char *host, const char *path, size_t path_len,
                                uint64_t limit, uint64_t timeout_ms, int *status_out,
                                uint8_t *err_out, size_t err_cap) {
    if (limit == 0u || limit > XB_MAX_GET_LIMIT) {
        xb_write_err(err_out, err_cap, "invalid response limit");
        return 0u;
    }
    if (!xb_net_init()) {
        xb_write_err(err_out, err_cap, "winsock init failed");
        return 0u;
    }

    uint64_t now = 0u;
    if (!xb_now_ms(&now)) {
        xb_write_err(err_out, err_cap, "monotonic clock unavailable");
        return 0u;
    }
    uint64_t overall_deadline = xb_deadline_after(now, timeout_ms);

    XbSigpipeGuard sg;
    xb_sigpipe_enter(&sg);

    SSL_CTX *ctx = NULL;
    SSL *ssl = NULL;
    xb_sock_t fd = XB_SOCK_INVALID;
    uint8_t *hdr = NULL;
    char *req = NULL;
    uint8_t *body = NULL;
    size_t body_len = 0u;
    uint64_t handle = 0u;
    int clean_done = 0;

    const char *conn_err = "tls connect failed";
    if (xb_connect_tls(host, 0u, XB_SOCK_INVALID, overall_deadline, &ctx, &ssl, &fd, &conn_err) != 0) {
        xb_write_err(err_out, err_cap, conn_err);
        goto done;
    }

    size_t host_len = strlen(host);
    size_t req_cap = path_len + host_len + 160u;
    req = (char *)malloc(req_cap);
    if (!req) {
        xb_write_err(err_out, err_cap, "out of memory");
        goto done;
    }
    int rn = snprintf(req, req_cap,
                      "GET %s HTTP/1.1\r\n"
                      "Host: %s\r\n"
                      "User-Agent: Blood-and-Metal/779\r\n"
                      "Accept: */*\r\n"
                      "Accept-Encoding: identity\r\n"
                      "Connection: close\r\n\r\n",
                      path, host);
    if (rn <= 0 || (size_t)rn >= req_cap) {
        xb_write_err(err_out, err_cap, "request formatting failed");
        goto done;
    }
    if (xb_ssl_write_all(ssl, fd, XB_SOCK_INVALID, overall_deadline, (const uint8_t *)req, (size_t)rn) != 0) {
        xb_write_err(err_out, err_cap, "https request write failed");
        goto done;
    }

    hdr = (uint8_t *)malloc(XB_MAX_HTTP_HEADER + 1u);
    if (!hdr) {
        xb_write_err(err_out, err_cap, "out of memory");
        goto done;
    }
    XbHttpHead head;
    int hrc = xb_http_read_headers(ssl, fd, XB_SOCK_INVALID, overall_deadline, hdr, &head);
    if (hrc != 0) {
        xb_write_err(err_out, err_cap,
                     (hrc == XB_ERR_IO) ? "https header read timeout or error"
                                        : "malformed https response headers");
        goto done;
    }
    if (status_out) *status_out = head.status;
    if (head.status != 200) {
        char sbuf[48];
        (void)snprintf(sbuf, sizeof(sbuf), "http status %d", head.status);
        xb_write_err(err_out, err_cap, sbuf);
        goto done;
    }

    XbReader reader;
    memset(&reader, 0, sizeof(reader));
    reader.ssl = ssl;
    reader.fd = fd;
    reader.wake_fd = XB_SOCK_INVALID;
    reader.overall_deadline_ms = overall_deadline;
    reader.init = hdr + head.header_end;
    reader.init_len = head.hdr_len - head.header_end;

    int brc = xb_http_read_body(&reader, &head, (size_t)limit, 1, &body, &body_len);
    if (brc != 0) {
        xb_write_err(err_out, err_cap,
                     (brc == XB_ERR_IO) ? "https body read timeout or error"
                                        : "https body framing or size error");
        goto done;
    }
    clean_done = 1;

    XbGetBuf *gb = (XbGetBuf *)calloc(1u, sizeof(*gb));
    if (!gb) {
        xb_write_err(err_out, err_cap, "out of memory");
        goto done;
    }
    gb->data = body;
    gb->len = body_len;
    body = NULL;
    handle = xb_get_handle_add(gb);
    if (handle == 0u) {
        free(gb->data);
        free(gb);
        xb_write_err(err_out, err_cap, "too many active get handles");
        goto done;
    }

done:
    if (ssl) {
        if (clean_done && !SSL_in_init(ssl)) {
            (void)SSL_shutdown(ssl);
        }
        SSL_free(ssl);
    }
    if (ctx) {
        SSL_CTX_free(ctx);
    }
    if (xb_sock_valid(fd)) {
        xb_sock_close(fd);
    }
    free(hdr);
    free(req);
    free(body);
    xb_sigpipe_leave(&sg);
    return handle;
}

static int xb_url_encode_ip(const uint8_t *src, size_t len, char *dst, size_t cap) {
    static const char hex[] = "0123456789ABCDEF";
    size_t out = 0u;
    for (size_t i = 0u; i < len; i++) {
        unsigned char c = (unsigned char)src[i];
        int unreserved = (c >= '0' && c <= '9') || (c >= 'A' && c <= 'Z') ||
                         (c >= 'a' && c <= 'z') || c == '-' || c == '_' || c == '~' || c == '.';
        if (unreserved) {
            if (out + 1u >= cap) return 0;
            dst[out++] = (char)c;
        } else {
            if (out + 3u >= cap) return 0;
            dst[out++] = '%';
            dst[out++] = hex[c >> 4];
            dst[out++] = hex[c & 15u];
        }
    }
    dst[out] = '\0';
    return 1;
}

/* Strict OpenSSL 3 RSA PKCS#1 v1.5 signature verification for Minecraft
 * services keys. Returns 1 valid, 0 invalid signature, -1 bad key/input. */
static int32_t xb_rsa_verify(const uint8_t *key_der, size_t key_len,
                             const uint8_t *msg, size_t msg_len,
                             const uint8_t *sig, size_t sig_len,
                             const EVP_MD *md) {
    static const uint8_t empty = 0u;
    if (!key_der || key_len == 0u || key_len > 1024u) return -1;
    if (sig_len > 4096u) return -1;
    if (!msg && msg_len != 0u) return -1;
    if (!sig && sig_len != 0u) return -1;
    const unsigned char *p = key_der;
    EVP_PKEY *pkey = d2i_PUBKEY(NULL, &p, (long)key_len);
    if (!pkey) {
        ERR_clear_error();
        return -1;
    }
    int bits = EVP_PKEY_get_bits(pkey);
    if (p != key_der + key_len || !EVP_PKEY_is_a(pkey, "RSA") || bits < 1024 || bits > 4096) {
        EVP_PKEY_free(pkey);
        ERR_clear_error();
        return -1;
    }
    int canon_len = i2d_PUBKEY(pkey, NULL);
    unsigned char *canon = NULL;
    if (canon_len <= 0 || (size_t)canon_len != key_len) {
        EVP_PKEY_free(pkey);
        ERR_clear_error();
        return -1;
    }
    int encoded_len = i2d_PUBKEY(pkey, &canon);
    if (encoded_len != canon_len || !canon ||
        CRYPTO_memcmp(canon, key_der, key_len) != 0) {
        OPENSSL_free(canon);
        EVP_PKEY_free(pkey);
        ERR_clear_error();
        return -1;
    }
    OPENSSL_free(canon);
    EVP_MD_CTX *ctx = EVP_MD_CTX_new();
    if (!ctx) {
        EVP_PKEY_free(pkey);
        ERR_clear_error();
        return -1;
    }
    int32_t result = -1;
    const unsigned char *m = msg ? msg : &empty;
    const unsigned char *s = sig ? sig : &empty;
    if (EVP_DigestVerifyInit(ctx, NULL, md, NULL, pkey) == 1) {
        int r = EVP_DigestVerify(ctx, s, sig_len, m, msg_len);
        if (r == 1) result = 1;
        else if (r == 0) result = 0;
    }
    if (result <= 0) ERR_clear_error();
    EVP_MD_CTX_free(ctx);
    EVP_PKEY_free(pkey);
    return result;
}

int32_t bam_rsa_verify_sha1(const uint8_t *key_der, size_t key_len,
                            const uint8_t *msg, size_t msg_len,
                            const uint8_t *sig, size_t sig_len) {
    return xb_rsa_verify(key_der, key_len, msg, msg_len, sig, sig_len, EVP_sha1());
}

int32_t bam_rsa_verify_sha256(const uint8_t *key_der, size_t key_len,
                              const uint8_t *msg, size_t msg_len,
                              const uint8_t *sig, size_t sig_len) {
    return xb_rsa_verify(key_der, key_len, msg, msg_len, sig, sig_len, EVP_sha256());
}

static int xb_chars_allowed(const uint8_t *p, size_t n, const char *allowed) {
    for (size_t i = 0u; i < n; i++) {
        if (p[i] == 0u || strchr(allowed, (int)p[i]) == NULL) return 0;
    }
    return 1;
}

static int32_t xb_build_profile_path(const uint8_t *name, size_t name_len,
                                     const uint8_t *proof, size_t proof_len,
                                     const uint8_t *address, size_t address_len,
                                     uint8_t *out, size_t capacity) {
    if (!out || !capacity || !name || !proof || (address_len && !address)) return -2;
    if (name_len == 0u || name_len > 16u ||
        !xb_chars_allowed(name, name_len, "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_")) return -2;
    if (proof_len != 40u ||
        !xb_chars_allowed(proof, proof_len, "0123456789ABCDEFGHIJKLMNOPQRSTUV")) return -2;
    if (address_len > 63u ||
        (address_len && !xb_chars_allowed(address, address_len, "0123456789abcdefABCDEF.:"))) return -2;
    if (address_len) {
        char addr_tmp[64];
        struct in_addr v4;
        struct in6_addr v6;
        memcpy(addr_tmp, address, address_len);
        addr_tmp[address_len] = '\0';
        if (inet_pton(AF_INET, addr_tmp, &v4) != 1 && inet_pton(AF_INET6, addr_tmp, &v6) != 1) return -2;
    }
    char encoded_ip[192];
    if (!xb_url_encode_ip(address, address_len, encoded_ip, sizeof(encoded_ip))) return -2;
    char path[512];
    int n = snprintf(path, sizeof(path), "/session/minecraft/hasJoined?username=%.*s&serverId=%.*s%s%.*s",
                     (int)name_len, (const char *)name, (int)proof_len, (const char *)proof,
                     address_len ? "&ip=" : "", (int)(address_len ? strlen(encoded_ip) : 0u),
                     address_len ? encoded_ip : "");
    if (n < 0 || (size_t)n >= sizeof(path) || (size_t)n >= capacity) return -2;
    memcpy(out, path, (size_t)n + 1u);
    return (int32_t)n;
}

int32_t bam_build_profile_path(const uint8_t *name, size_t name_len,
                               const uint8_t *proof, size_t proof_len,
                               const uint8_t *address, size_t address_len,
                               uint8_t *out, size_t capacity) {
    return xb_build_profile_path(name, name_len, proof, proof_len, address, address_len, out, capacity);
}

/* Invoked exclusively from the authentication worker. Never accept a URL,
 * return a redirect to a client, or log the query string. */
int bam_check_profile(const char *name, const char *proof, const char *address,
                      uint8_t *out, size_t capacity) {
    if (!out || !capacity || capacity > 65536 || !name || !proof || !address) return -2;
    char path[512];
    int32_t built = xb_build_profile_path((const uint8_t *)name, strlen(name),
                                          (const uint8_t *)proof, strlen(proof),
                                          (const uint8_t *)address, strlen(address),
                                          (uint8_t *)path, sizeof(path));
    if (built < 0) return -2;
    int n = (int)built;
    int status = 0;
    uint8_t error[96] = {0};
    uint64_t h = xb_get_endpoint("sessionserver.mojang.com", path, (size_t)n,
                                  capacity, 8000u, &status, error, sizeof(error));
    OPENSSL_cleanse(path, sizeof(path));
    if (!h) return status == 204 ? -1 : -2;
    int64_t length = xb_http_tls_get_len(h);
    int64_t got = -2;
    if (length > 0 && (uint64_t)length <= capacity)
        got = xb_http_tls_get_copy(h, out, (size_t)length);
    xb_http_tls_get_free(h);
    return got > 0 && got == length ? (int)got : -2;
}

/* ------------------------------------------------------------------------- */
/* Lazy bounded FIFO pthread worker for Discord HTTPS POST                   */
/* ------------------------------------------------------------------------- */

typedef struct XbPostJob {
    char host[32];
    char *path;
    size_t path_len;
    char *body;
    size_t body_len;
    char *auth;
    size_t auth_len;
    uint16_t loopback_port;
} XbPostJob;

static xb_mutex_t g_mu = XB_MUTEX_INIT;
static xb_cond_t g_cond;
static xb_cond_t g_drain_cond;
static int g_cond_init = 0;

static xb_thread_t g_worker;
static int g_started = 0;
static int g_shutting_down = 0;
static int g_stop = 0;
static int g_in_flight = 0;
static xb_sock_t g_wake_r = XB_SOCK_INVALID;
static xb_sock_t g_wake_w = XB_SOCK_INVALID;

static XbPostJob g_jobs[XB_QUEUE_CAP];
static size_t g_job_head = 0u;
static size_t g_job_tail = 0u;
static size_t g_job_count = 0u;

static int32_t g_statuses[XB_STATUS_CAP];
static size_t g_st_head = 0u;
static size_t g_st_tail = 0u;
static size_t g_st_count = 0u;

static void xb_job_free(XbPostJob *job) {
    if (!job) {
        return;
    }
    if (job->auth) {
        OPENSSL_cleanse(job->auth, job->auth_len);
        free(job->auth);
    }
    if (job->body) {
        OPENSSL_cleanse(job->body, job->body_len);
        free(job->body);
    }
    if (job->path) {
        /* Webhook paths can contain secret tokens. */
        OPENSSL_cleanse(job->path, job->path_len);
        free(job->path);
    }
    OPENSSL_cleanse(job, sizeof(*job));
}

static void xb_status_push_locked(int32_t status) {
    if (g_st_count >= XB_STATUS_CAP) {
        g_st_head = (g_st_head + 1u) % XB_STATUS_CAP;
        g_st_count--;
    }
    g_statuses[g_st_tail] = status;
    g_st_tail = (g_st_tail + 1u) % XB_STATUS_CAP;
    g_st_count++;
}

static int xb_make_wake_pipe(xb_sock_t fds[2]) {
#ifdef _WIN32
    fds[0] = XB_SOCK_INVALID;
    fds[1] = XB_SOCK_INVALID;
    xb_sock_t r = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    if (r == XB_SOCK_INVALID) {
        return 0;
    }
    struct sockaddr_in raddr;
    memset(&raddr, 0, sizeof(raddr));
    raddr.sin_family = AF_INET;
    raddr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    raddr.sin_port = 0;
    if (bind(r, (struct sockaddr *)&raddr, (int)sizeof(raddr)) != 0) {
        xb_sock_close(r);
        return 0;
    }
    int rlen = (int)sizeof(raddr);
    if (getsockname(r, (struct sockaddr *)&raddr, &rlen) != 0) {
        xb_sock_close(r);
        return 0;
    }
    xb_sock_t w = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    if (w == XB_SOCK_INVALID) {
        xb_sock_close(r);
        return 0;
    }
    struct sockaddr_in waddr;
    memset(&waddr, 0, sizeof(waddr));
    waddr.sin_family = AF_INET;
    waddr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    waddr.sin_port = 0;
    if (bind(w, (struct sockaddr *)&waddr, (int)sizeof(waddr)) != 0) {
        xb_sock_close(w);
        xb_sock_close(r);
        return 0;
    }
    int wlen = (int)sizeof(waddr);
    if (getsockname(w, (struct sockaddr *)&waddr, &wlen) != 0) {
        xb_sock_close(w);
        xb_sock_close(r);
        return 0;
    }
    if (connect(w, (struct sockaddr *)&raddr, (int)sizeof(raddr)) != 0 ||
        connect(r, (struct sockaddr *)&waddr, (int)sizeof(waddr)) != 0) {
        xb_sock_close(w);
        xb_sock_close(r);
        return 0;
    }
    if (xb_set_nonblocking(r) != 0 || xb_set_nonblocking(w) != 0) {
        xb_sock_close(w);
        xb_sock_close(r);
        return 0;
    }
    fds[0] = r;
    fds[1] = w;
    return 1;
#else
    if (pipe(fds) != 0) {
        fds[0] = XB_SOCK_INVALID;
        fds[1] = XB_SOCK_INVALID;
        return 0;
    }
    for (int i = 0; i < 2; i++) {
        int fl = fcntl(fds[i], F_GETFL, 0);
        int fdfl = fcntl(fds[i], F_GETFD, 0);
        if (fl < 0 || fcntl(fds[i], F_SETFL, fl | O_NONBLOCK) != 0 ||
            fdfl < 0 || fcntl(fds[i], F_SETFD, fdfl | FD_CLOEXEC) != 0) {
            close(fds[0]);
            close(fds[1]);
            fds[0] = XB_SOCK_INVALID;
            fds[1] = XB_SOCK_INVALID;
            return 0;
        }
    }
    return 1;
#endif
}

static void xb_write_wake_byte(xb_sock_t fd) {
    if (!xb_sock_valid(fd)) {
        return;
    }
#ifdef _WIN32
    uint8_t b = 1u;
    (void)send(fd, (const char *)&b, 1, 0);
#else
    XbSigpipeGuard sg;
    xb_sigpipe_enter(&sg);
    uint8_t b = 1u;
    ssize_t r;
    do {
        r = write(fd, &b, 1u);
    } while (r < 0 && errno == EINTR);
    (void)r;
    xb_sigpipe_leave(&sg);
#endif
}

static int32_t xb_execute_post(const XbPostJob *job, xb_sock_t wake_r) {
    uint64_t now = 0u;
    if (!xb_now_ms(&now)) {
        return XB_ERR_INVALID;
    }
    uint64_t overall_deadline = xb_deadline_after(now, XB_POST_DEADLINE_MS);

    SSL_CTX *ctx = NULL;
    SSL *ssl = NULL;
    xb_sock_t fd = XB_SOCK_INVALID;
    char *req_hdr = NULL;
    size_t req_hdr_cap = 0u;
    uint8_t *resp_hdr = NULL;
    int32_t status_out = XB_ERR_INVALID;
    int clean_done = 0;

    const char *conn_err = NULL;
    int crc = xb_connect_tls(job->host, job->loopback_port, wake_r,
                             overall_deadline, &ctx, &ssl, &fd, &conn_err);
    if (crc != 0) {
        status_out = crc;
        goto done;
    }

    size_t host_len = strlen(job->host);
    req_hdr_cap = job->path_len + host_len + job->auth_len + 256u;
    req_hdr = (char *)malloc(req_hdr_cap);
    if (!req_hdr) {
        status_out = XB_ERR_INVALID;
        goto done;
    }
    int hn = 0;
    if (job->auth_len > 0u && job->auth != NULL) {
        hn = snprintf(req_hdr, req_hdr_cap,
                      "POST %s HTTP/1.1\r\n"
                      "Host: %s\r\n"
                      "User-Agent: xbeichen\r\n"
                      "Accept: application/json, */*\r\n"
                      "Accept-Encoding: identity\r\n"
                      "Content-Type: application/json\r\n"
                      "Content-Length: %zu\r\n"
                      "Authorization: %s\r\n"
                      "Connection: close\r\n\r\n",
                      job->path, job->host, job->body_len, job->auth);
    } else {
        hn = snprintf(req_hdr, req_hdr_cap,
                      "POST %s HTTP/1.1\r\n"
                      "Host: %s\r\n"
                      "User-Agent: xbeichen\r\n"
                      "Accept: application/json, */*\r\n"
                      "Accept-Encoding: identity\r\n"
                      "Content-Type: application/json\r\n"
                      "Content-Length: %zu\r\n"
                      "Connection: close\r\n\r\n",
                      job->path, job->host, job->body_len);
    }
    if (hn <= 0 || (size_t)hn >= req_hdr_cap) {
        status_out = XB_ERR_INVALID;
        goto done;
    }

    int wrc = xb_ssl_write_all(ssl, fd, wake_r, overall_deadline,
                               (const uint8_t *)req_hdr, (size_t)hn);
    if (wrc != 0) {
        status_out = wrc;
        goto done;
    }
    if (job->body_len > 0u && job->body != NULL) {
        wrc = xb_ssl_write_all(ssl, fd, wake_r, overall_deadline,
                               (const uint8_t *)job->body, job->body_len);
        if (wrc != 0) {
            status_out = wrc;
            goto done;
        }
    }

    resp_hdr = (uint8_t *)malloc(XB_MAX_HTTP_HEADER + 1u);
    if (!resp_hdr) {
        status_out = XB_ERR_INVALID;
        goto done;
    }
    XbHttpHead head;
    int hrc = xb_http_read_headers(ssl, fd, wake_r, overall_deadline, resp_hdr, &head);
    if (hrc != 0) {
        status_out = hrc;
        goto done;
    }

    XbReader reader;
    memset(&reader, 0, sizeof(reader));
    reader.ssl = ssl;
    reader.fd = fd;
    reader.wake_fd = wake_r;
    reader.overall_deadline_ms = overall_deadline;
    reader.init = resp_hdr + head.header_end;
    reader.init_len = head.hdr_len - head.header_end;

    size_t discarded = 0u;
    int brc = xb_http_read_body(&reader, &head, XB_MAX_POST_RESP_BODY, 0, NULL, &discarded);
    if (brc != 0) {
        status_out = brc;
        goto done;
    }
    clean_done = 1;
    status_out = (int32_t)head.status;

done:
    if (ssl) {
        if (clean_done && !atomic_load(&g_stop_atomic) && !SSL_in_init(ssl)) {
            (void)SSL_shutdown(ssl);
        }
        SSL_free(ssl);
    }
    if (ctx) {
        SSL_CTX_free(ctx);
    }
    if (xb_sock_valid(fd)) {
        xb_sock_close(fd);
    }
    if (req_hdr) {
        OPENSSL_cleanse(req_hdr, req_hdr_cap);
        free(req_hdr);
    }
    free(resp_hdr);
    return status_out;
}

static void xb_worker_body(void) {
    XbSigpipeGuard sg;
    xb_sigpipe_enter(&sg);

    for (;;) {
        xb_mutex_lock(&g_mu);
        while (g_job_count == 0u && !g_stop) {
            (void)xb_cond_wait(&g_cond, &g_mu);
        }
        if (g_stop) {
            xb_mutex_unlock(&g_mu);
            break;
        }
        XbPostJob job = g_jobs[g_job_head];
        memset(&g_jobs[g_job_head], 0, sizeof(g_jobs[g_job_head]));
        g_job_head = (g_job_head + 1u) % XB_QUEUE_CAP;
        g_job_count--;
        g_in_flight = 1;
        xb_sock_t wake_r = g_wake_r;
        xb_mutex_unlock(&g_mu);

        int32_t st = xb_execute_post(&job, wake_r);
        xb_job_free(&job);

        xb_mutex_lock(&g_mu);
        xb_status_push_locked(st);
        g_in_flight = 0;
        if (g_shutting_down && g_job_count == 0u) {
            (void)xb_cond_broadcast(&g_drain_cond);
        }
        xb_mutex_unlock(&g_mu);
    }

    xb_sigpipe_leave(&sg);
}

#ifdef _WIN32
static DWORD WINAPI xb_worker_main(LPVOID arg) {
    (void)arg;
    xb_worker_body();
    return 0;
}
#else
static void *xb_worker_main(void *arg) {
    (void)arg;
    xb_worker_body();
    return NULL;
}
#endif

int32_t xb_http_tls_submit(const uint8_t *url, size_t url_len,
                           const uint8_t *json_body, size_t body_len,
                           const uint8_t *auth_header, size_t auth_len,
                           uint32_t loopback_port) {
    if (loopback_port > 65535u) {
        return 0;
    }
    if (body_len > XB_MAX_POST_BODY || (body_len > 0u && !json_body)) {
        return 0;
    }
    if (!xb_validate_auth(auth_header, auth_len)) {
        return 0;
    }
    if (!xb_net_init()) {
        return 0;
    }

    char host[64];
    char path[XB_MAX_PATH + 1u];
    size_t path_len = 0u;
    if (!xb_parse_url(url, url_len, XB_MODE_POST, host, path, &path_len)) {
        return 0;
    }

    XbPostJob job;
    memset(&job, 0, sizeof(job));
    size_t host_len = strlen(host);
    if (host_len == 0u || host_len >= sizeof(job.host)) {
        return 0;
    }
    memcpy(job.host, host, host_len + 1u);
    job.path = (char *)malloc(path_len + 1u);
    if (!job.path) {
        return 0;
    }
    memcpy(job.path, path, path_len + 1u);
    job.path_len = path_len;

    if (body_len > 0u) {
        job.body = (char *)malloc(body_len);
        if (!job.body) {
            xb_job_free(&job);
            return 0;
        }
        memcpy(job.body, json_body, body_len);
        job.body_len = body_len;
    }
    if (auth_len > 0u) {
        job.auth = (char *)malloc(auth_len + 1u);
        if (!job.auth) {
            xb_job_free(&job);
            return 0;
        }
        memcpy(job.auth, auth_header, auth_len);
        job.auth[auth_len] = '\0';
        job.auth_len = auth_len;
    }
    job.loopback_port = (uint16_t)loopback_port;

    xb_mutex_lock(&g_mu);
    if (g_shutting_down || g_job_count >= XB_QUEUE_CAP) {
        xb_mutex_unlock(&g_mu);
        xb_job_free(&job);
        return 0;
    }
    if (!g_started) {
        if (!g_cond_init) {
            if (!xb_cond_init_monotonic(&g_cond)) {
                xb_mutex_unlock(&g_mu);
                xb_job_free(&job);
                return 0;
            }
            if (!xb_cond_init_monotonic(&g_drain_cond)) {
                (void)xb_cond_destroy(&g_cond);
                xb_mutex_unlock(&g_mu);
                xb_job_free(&job);
                return 0;
            }
            g_cond_init = 1;
        }
        xb_sock_t pfds[2] = { XB_SOCK_INVALID, XB_SOCK_INVALID };
        if (!xb_make_wake_pipe(pfds)) {
            xb_mutex_unlock(&g_mu);
            xb_job_free(&job);
            return 0;
        }
        g_wake_r = pfds[0];
        g_wake_w = pfds[1];
        g_stop = 0;
        atomic_store(&g_stop_atomic, 0);
#ifdef _WIN32
        g_worker = CreateThread(NULL, 0, xb_worker_main, NULL, 0, NULL);
        if (!g_worker) {
            xb_sock_close(g_wake_r);
            xb_sock_close(g_wake_w);
            g_wake_r = XB_SOCK_INVALID;
            g_wake_w = XB_SOCK_INVALID;
            xb_mutex_unlock(&g_mu);
            xb_job_free(&job);
            return 0;
        }
#else
        if (pthread_create(&g_worker, NULL, xb_worker_main, NULL) != 0) {
            xb_sock_close(g_wake_r);
            xb_sock_close(g_wake_w);
            g_wake_r = XB_SOCK_INVALID;
            g_wake_w = XB_SOCK_INVALID;
            xb_mutex_unlock(&g_mu);
            xb_job_free(&job);
            return 0;
        }
#endif
        g_started = 1;
    }

    g_jobs[g_job_tail] = job;
    g_job_tail = (g_job_tail + 1u) % XB_QUEUE_CAP;
    g_job_count++;
    (void)xb_cond_signal(&g_cond);
    xb_mutex_unlock(&g_mu);
    return 1;
}

int32_t xb_http_tls_poll_status(void) {
    int32_t st = 0;
    xb_mutex_lock(&g_mu);
    if (g_st_count > 0u) {
        st = g_statuses[g_st_head];
        g_st_head = (g_st_head + 1u) % XB_STATUS_CAP;
        g_st_count--;
    }
    xb_mutex_unlock(&g_mu);
    return st;
}

int32_t xb_http_tls_shutdown(void) {
    xb_mutex_lock(&g_mu);
    if (g_shutting_down) {
        uint64_t now = 0u;
        if (g_cond_init && xb_now_ms(&now)) {
            uint64_t wait_dl = xb_deadline_after(now, XB_SHUTDOWN_WAIT_MS);
            while (g_shutting_down) {
                int wr = xb_cond_timedwait_deadline(&g_drain_cond, &g_mu, wait_dl);
                if (wr != 0 && wr != EINTR) {
                    break;
                }
            }
        }
        xb_mutex_unlock(&g_mu);
        return 0;
    }
    if (!g_started) {
        xb_mutex_unlock(&g_mu);
        return 0;
    }

    g_shutting_down = 1;

    /* Phase 1: short bounded grace period so fast in-flight jobs complete. */
    uint64_t now = 0u;
    if (xb_now_ms(&now)) {
        uint64_t grace_dl = xb_deadline_after(now, XB_SHUTDOWN_GRACE_MS);
        while ((g_job_count > 0u || g_in_flight) && !g_stop) {
            int wr = xb_cond_timedwait_deadline(&g_drain_cond, &g_mu, grace_dl);
            if (wr == ETIMEDOUT || (wr != 0 && wr != EINTR)) {
                break;
            }
        }
    }

    /* Phase 2: signal stop across condvar, wake pipe, and DNS condvar, then join. */
    g_stop = 1;
    atomic_store(&g_stop_atomic, 1);
    xb_write_wake_byte(g_wake_w);
    (void)xb_cond_broadcast(&g_cond);
    xb_thread_t th = g_worker;
    xb_mutex_unlock(&g_mu);

    xb_dns_broadcast_stop();
#ifdef _WIN32
    (void)WaitForSingleObject(th, INFINITE);
    (void)CloseHandle(th);
    g_worker = NULL;
#else
    (void)pthread_join(th, NULL);
#endif

    xb_mutex_lock(&g_mu);
    while (g_job_count > 0u) {
        XbPostJob leftover = g_jobs[g_job_head];
        memset(&g_jobs[g_job_head], 0, sizeof(g_jobs[g_job_head]));
        g_job_head = (g_job_head + 1u) % XB_QUEUE_CAP;
        g_job_count--;
        xb_job_free(&leftover);
    }
    g_job_head = 0u;
    g_job_tail = 0u;
    if (xb_sock_valid(g_wake_r)) {
        xb_sock_close(g_wake_r);
        g_wake_r = XB_SOCK_INVALID;
    }
    if (xb_sock_valid(g_wake_w)) {
        xb_sock_close(g_wake_w);
        g_wake_w = XB_SOCK_INVALID;
    }
    g_started = 0;
    g_in_flight = 0;
    g_stop = 0;
    atomic_store(&g_stop_atomic, 0);
    g_shutting_down = 0;
    (void)xb_cond_broadcast(&g_drain_cond);
    xb_mutex_unlock(&g_mu);
    return 0;
}
