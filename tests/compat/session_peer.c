/* Run only as a child on anonymous pipes. This native fixture has no sockets.
 * The verification callback compares the independent digest from the stock peer. */
#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

extern uint64_t bam_session_start(const uint8_t *, size_t, const uint8_t *, size_t, uint8_t *, size_t);
extern int32_t bam_session_key(uint64_t, const uint8_t *, size_t, const uint8_t *, size_t);
extern int32_t bam_session_result(uint64_t, uint8_t *, size_t);
extern int32_t bam_session_stream(uint64_t, uint8_t, uint8_t *, size_t);
extern int32_t bam_session_release(uint64_t);

static char expected[41];
static const char *identity;
int bam_check_profile(const char *name, const char *proof, const char *ip, uint8_t *out, size_t size) {
    assert(!strcmp(identity, name) && !*ip && size >= 2);
    assert(!strcmp(expected, proof));
    memcpy(out, "ok", 2);
    return 2;
}

static unsigned size_in(void) {
    int a = getchar(), b = getchar();
    assert(a >= 0 && b >= 0);
    return (unsigned)(a * 256 + b);
}

int main(int argc, char **argv) {
    assert(argc == 2);
    identity = argv[1];
    uint8_t hello[52], reply[128], msg[8192];
    uint64_t token = bam_session_start((const uint8_t *)identity, strlen(identity), NULL, 0, hello, sizeof(hello));
    assert(token);
    assert(!bam_session_stream(token, 0, msg, 1));
    putchar(0);
    putchar(61);
    assert(fwrite(hello, 1, 8, stdout) == 8);
    putchar(6);
    fputs("server", stdout);
    putchar(44);
    assert(fwrite(hello + 8, 1, 44, stdout) == 44);
    putchar(1);
    fflush(stdout);
    size_t n = size_in();
    assert(n <= sizeof(reply) && fread(reply, 1, n, stdin) == n);
    assert(fread(expected, 1, 40, stdin) == 40);
    assert(n == 77 && reply[0] == 44);
    assert(bam_session_key(token, reply + 1, 44, reply + 45, 32) == 1);
    assert(bam_session_key(token, reply + 1, 44, reply + 45, 32) == 0);
    int status = 0;
    struct timespec pause = {0, 1000000};
    for (int i = 0; !status && i < 500; ++i) {
        status = bam_session_result(token, NULL, 0);
        if (!status) nanosleep(&pause, NULL);
    }
    assert(status == 2 && bam_session_result(token, msg, 2) == 2 && !memcmp(msg, "ok", 2));
    putchar(1);
    fflush(stdout);
    while ((n = size_in()) != 0) {
        assert(n <= sizeof(msg) && fread(msg, 1, n, stdin) == n);
        for (size_t at=0; at<n; at+=13) {
            assert(bam_session_stream(token, 0, msg+at, n-at>13 ? 13 : n-at));
        }
        for (size_t i=0; i<n; ++i) msg[i] ^= (uint8_t)(i+23);
        for (size_t at=0; at<n; at+=87) {
            assert(bam_session_stream(token, 1, msg+at, n-at>87 ? 87 : n-at));
        }
        assert(fwrite(msg, 1, n, stdout) == n);
        fflush(stdout);
    }
    bam_session_release(token);
    assert(!bam_session_stream(token, 0, msg, 1));
    assert(bam_session_result(token, NULL, 0) < 0);
    return 0;
}
