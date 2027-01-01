/* SPDX-License-Identifier: MIT
 * Portable C11 dynamic loader and bounded off-heap arena for Marrow's native
 * runtime (`libmarrow.so`, `libmarrow.dylib`, `marrow.dll`).
 *
 * Supports POSIX (`dlopen`/`dlsym`/`dlclose`) and Windows
 * (`LoadLibraryW`/`GetProcAddress`).  On Windows `marrow.dll` is intentionally
 * never passed to `FreeLibrary` on close, matching Marrow's runtime shutdown
 * contract (the runtime leaves process-lifetime state that is unsafe to unmap).
 * On POSIX an initialized `libmarrow.so` is also never unloaded for the same
 * reason; only handles closed before initialization are passed to `dlclose`.
 */
#if !defined(_WIN32)
#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#endif

#include <errno.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#  define WIN32_LEAN_AND_MEAN
#  include <windows.h>
#  include <malloc.h>
#else
#  include <dlfcn.h>
#  include <pthread.h>
#endif

#define XB_MARROW_EXPECTED_ABI 1
#define XB_MARROW_MAX_PATH 4096u
#define XB_MARROW_MAX_REGIONS 64u
#define XB_MARROW_MAX_HANDLES 64u
#define XB_MARROW_ARENA_ALIGN 128u
#define XB_MARROW_ARENA_MAX_BYTES (256u * 1024u * 1024u)
#define XB_MARROW_SYNC_MAX_BYTES 1048576u

typedef int32_t (*MarrowAbiVersionFn)(void);
typedef int32_t (*MarrowInitFn)(uint64_t frame_addr, uint64_t gl_loader);
typedef void (*MarrowShutdownFn)(void);
typedef uint32_t (*MarrowDispatchFn)(uint64_t frame_addr, uint64_t hook_bit);
typedef void (*MarrowOnResizeFn)(uint64_t frame_addr, int32_t w, int32_t h);
typedef int32_t (*MarrowPollControlFn)(uint64_t frame_addr);
typedef int32_t (*MarrowReloadModFn)(
    uint64_t slot,
    uint64_t dll_ptr,
    uint64_t dll_len,
    uint64_t shadow_ptr,
    uint64_t shadow_len);
typedef int64_t (*MarrowMmapClotFn)(uint64_t slot, uint64_t path_ptr, uint64_t path_len);
typedef int64_t (*MarrowQueryFn)(uint64_t kind, uint64_t arg, uint64_t out_ptr, uint64_t out_len);
typedef int32_t (*MarrowSetConfigFn)(
    uint64_t flags,
    uint64_t key_ptr,
    uint64_t key_len,
    uint64_t val_ptr,
    uint64_t val_len);

typedef struct XbMarrowHandle {
    void *lib;
    int initialized;
    MarrowAbiVersionFn abi_version;
    MarrowInitFn init;
    MarrowShutdownFn shutdown;
    MarrowDispatchFn dispatch;
    MarrowOnResizeFn on_resize;
    MarrowPollControlFn poll_control;
    MarrowReloadModFn reload_mod;
    MarrowMmapClotFn mmap_clot;
    MarrowQueryFn query;
    MarrowSetConfigFn set_config;
} XbMarrowHandle;

typedef struct XbMarrowSlot {
    int in_use;
    int closing;
    uint32_t generation;
    uint32_t in_flight;
    XbMarrowHandle handle;
} XbMarrowSlot;

typedef struct XbArenaRegion {
    uint8_t *base;
    size_t size;
} XbArenaRegion;

#ifdef _WIN32
static SRWLOCK g_marrow_lock = SRWLOCK_INIT;
static void xb_lock(void) { AcquireSRWLockExclusive(&g_marrow_lock); }
static void xb_unlock(void) { ReleaseSRWLockExclusive(&g_marrow_lock); }
#else
static pthread_mutex_t g_marrow_lock = PTHREAD_MUTEX_INITIALIZER;
static void xb_lock(void) { (void)pthread_mutex_lock(&g_marrow_lock); }
static void xb_unlock(void) { (void)pthread_mutex_unlock(&g_marrow_lock); }
#endif

static XbMarrowSlot g_handles[XB_MARROW_MAX_HANDLES];
static uint32_t g_next_generation = 1u;
static uint64_t g_active_initialized_handle = 0u;
static XbArenaRegion g_regions[XB_MARROW_MAX_REGIONS];
static _Thread_local char g_last_error[512] = { 0 };
static const uint8_t g_empty_byte[1] = { 0u };

static void xb_clear_error(void) {
    g_last_error[0] = '\0';
}

static void xb_set_error(const char *msg) {
    snprintf(
        g_last_error,
        sizeof(g_last_error),
        "%s",
        (msg && msg[0] != '\0') ? msg : "unknown marrow loader error");
}

static int xb_contains_nul(const uint8_t *p, size_t n) {
    if (!p) {
        return 0;
    }
    return memchr(p, 0, n) != NULL;
}

static XbMarrowHandle *xb_handle_locked(uint64_t handle, size_t *out_slot) {
    if (handle == 0u) {
        return NULL;
    }
    uint32_t low = (uint32_t)(handle & 0xFFFFFFFFu);
    uint32_t high = (uint32_t)(handle >> 32);
    if (low == 0u || low > (uint32_t)XB_MARROW_MAX_HANDLES || high == 0u) {
        return NULL;
    }
    size_t idx = (size_t)(low - 1u);
    XbMarrowSlot *slot = &g_handles[idx];
    if (!slot->in_use || slot->generation != high) {
        return NULL;
    }
    if (out_slot) {
        *out_slot = idx;
    }
    return &slot->handle;
}

static void *xb_load_library(const char *path, char *err, size_t err_cap) {
#ifdef _WIN32
    int wide_len = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, path, -1, NULL, 0);
    if (wide_len <= 0) {
        snprintf(err, err_cap, "invalid UTF-8 library path");
        return NULL;
    }
    wchar_t *wide = (wchar_t *)malloc((size_t)wide_len * sizeof(wchar_t));
    if (!wide) {
        snprintf(err, err_cap, "out of memory converting library path");
        return NULL;
    }
    MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, path, -1, wide, wide_len);
    HMODULE mod = LoadLibraryW(wide);
    free(wide);
    if (!mod) {
        DWORD code = GetLastError();
        snprintf(err, err_cap, "LoadLibraryW failed (error %lu)", (unsigned long)code);
        return NULL;
    }
    return (void *)mod;
#else
    dlerror();
    void *lib = dlopen(path, RTLD_NOW | RTLD_LOCAL);
    if (!lib) {
        const char *e = dlerror();
        snprintf(err, err_cap, "%s", e ? e : "dlopen failed");
        return NULL;
    }
    return lib;
#endif
}

static void xb_unload_library(void *lib) {
    if (!lib) {
        return;
    }
#ifdef _WIN32
    /* Only used for failed-open cleanup before initialization. */
    FreeLibrary((HMODULE)lib);
#else
    dlclose(lib);
#endif
}

static void *xb_lookup_symbol(void *lib, const char *name) {
#ifdef _WIN32
    return (void *)GetProcAddress((HMODULE)lib, name);
#else
    dlerror();
    void *sym = dlsym(lib, name);
    const char *err = dlerror();
    if (err != NULL) {
        return NULL;
    }
    return sym;
#endif
}

uint64_t xb_marrow_open(const uint8_t *path_ptr, size_t path_len) {
    xb_clear_error();
    if (!path_ptr || path_len == 0u) {
        xb_set_error("empty runtime path");
        return 0u;
    }
    if (path_len >= XB_MARROW_MAX_PATH) {
        xb_set_error("runtime path too long");
        return 0u;
    }
    if (xb_contains_nul(path_ptr, path_len)) {
        xb_set_error("runtime path contains interior NUL");
        return 0u;
    }
    char *path = (char *)malloc(path_len + 1u);
    if (!path) {
        xb_set_error("out of memory copying runtime path");
        return 0u;
    }
    memcpy(path, path_ptr, path_len);
    path[path_len] = '\0';

    char err[256] = { 0 };
    void *lib = xb_load_library(path, err, sizeof(err));
    free(path);
    if (!lib) {
        xb_set_error(err);
        return 0u;
    }

    XbMarrowHandle tmp;
    memset(&tmp, 0, sizeof(tmp));
    tmp.lib = lib;

    void *sym = NULL;
#define XB_RESOLVE_TYPED(member, name, type)                                         \
    do {                                                                             \
        sym = xb_lookup_symbol(lib, name);                                           \
        if (!sym) {                                                                  \
            snprintf(err, sizeof(err), "missing required symbol %s", name);          \
            goto fail;                                                               \
        }                                                                            \
        tmp.member = (type)(uintptr_t)sym;                                           \
    } while (0)

    XB_RESOLVE_TYPED(abi_version, "marrow_abi_version", MarrowAbiVersionFn);
    XB_RESOLVE_TYPED(init, "marrow_init", MarrowInitFn);
    XB_RESOLVE_TYPED(shutdown, "marrow_shutdown", MarrowShutdownFn);
    XB_RESOLVE_TYPED(dispatch, "marrow_dispatch", MarrowDispatchFn);
    XB_RESOLVE_TYPED(on_resize, "marrow_on_resize", MarrowOnResizeFn);
    XB_RESOLVE_TYPED(poll_control, "marrow_poll_control", MarrowPollControlFn);
    XB_RESOLVE_TYPED(reload_mod, "marrow_reload_mod", MarrowReloadModFn);
    XB_RESOLVE_TYPED(mmap_clot, "marrow_mmap_clot", MarrowMmapClotFn);
    XB_RESOLVE_TYPED(query, "marrow_query", MarrowQueryFn);
    XB_RESOLVE_TYPED(set_config, "marrow_set_config", MarrowSetConfigFn);
#undef XB_RESOLVE_TYPED

    int32_t abi = tmp.abi_version();
    if (abi != XB_MARROW_EXPECTED_ABI) {
        snprintf(
            err,
            sizeof(err),
            "marrow_abi_version returned %d (expected %d)",
            (int)abi,
            (int)XB_MARROW_EXPECTED_ABI);
        goto fail;
    }

    xb_lock();
    size_t slot_idx = XB_MARROW_MAX_HANDLES;
    for (size_t i = 0u; i < XB_MARROW_MAX_HANDLES; i++) {
        if (!g_handles[i].in_use) {
            slot_idx = i;
            break;
        }
    }
    if (slot_idx == XB_MARROW_MAX_HANDLES) {
        xb_unlock();
        xb_unload_library(lib);
        xb_set_error("too many open marrow runtime handles");
        return 0u;
    }
    uint32_t generation = g_next_generation;
    if (generation == 0u) {
        generation = 1u;
    }
    g_next_generation = generation + 1u;
    if (g_next_generation == 0u) {
        g_next_generation = 1u;
    }
    XbMarrowSlot *slot = &g_handles[slot_idx];
    memset(slot, 0, sizeof(*slot));
    slot->in_use = 1;
    slot->generation = generation;
    slot->handle = tmp;
    uint64_t handle =
        ((uint64_t)generation << 32) | (uint64_t)(slot_idx + 1u);
    xb_unlock();
    return handle;

fail:
    xb_unload_library(lib);
    xb_set_error(err);
    return 0u;
}

int32_t xb_marrow_close(uint64_t handle) {
    xb_clear_error();
    xb_lock();
    size_t slot_idx = 0u;
    if (!xb_handle_locked(handle, &slot_idx)) {
        xb_unlock();
        xb_set_error("invalid, stale, or closed runtime handle");
        return -1;
    }
    XbMarrowSlot *slot = &g_handles[slot_idx];
    if (slot->closing) {
        xb_unlock();
        xb_set_error("runtime handle is already closing");
        return -1;
    }
    if (slot->in_flight > 0u) {
        xb_unlock();
        xb_set_error("runtime handle has an active dispatch");
        return -EBUSY;
    }
    slot->closing = 1;
    XbMarrowHandle *h = &slot->handle;
    int was_initialized = h->initialized;
    void *lib = h->lib;
    MarrowShutdownFn shutdown_fn = NULL;
    if (was_initialized) {
        /* Mark the handle uninitialized before invoking shutdown outside the
         * lock so a synchronous host upcall during HOOK_SHUTDOWN can re-enter
         * loader APIs without deadlocking on g_marrow_lock. */
        h->initialized = 0;
        shutdown_fn = h->shutdown;
        if (g_active_initialized_handle == handle) {
            g_active_initialized_handle = 0u;
        }
    }
    if (was_initialized) {
        xb_unlock();
        if (shutdown_fn) {
            shutdown_fn();
        }
        xb_lock();
    }
#ifdef _WIN32
    /* Deliberately never FreeLibrary(marrow.dll): Marrow shutdown leaves
     * process-lifetime runtime state that is unsafe to unmap. Drop only the
     * host-side handle record. */
    (void)lib;
#else
    /* An initialized libmarrow.so also owns process-lifetime state and worker
     * threads, so only handles closed before initialization are unloaded. */
    if (!was_initialized && lib) {
        xb_unload_library(lib);
    }
#endif
    memset(h, 0, sizeof(*h));
    slot->in_use = 0;
    slot->closing = 0;
    xb_unlock();
    return 0;
}

int32_t xb_marrow_set_config(
    uint64_t handle,
    uint64_t flags,
    const uint8_t *key_ptr,
    size_t key_len,
    const uint8_t *val_ptr,
    size_t val_len) {
    xb_clear_error();
    xb_lock();
    size_t slot_idx = 0u;
    if (!xb_handle_locked(handle, &slot_idx)) {
        xb_unlock();
        xb_set_error("invalid, stale, or closed runtime handle");
        return -1;
    }
    XbMarrowHandle *h = &g_handles[slot_idx].handle;
    if (!key_ptr || key_len == 0u) {
        xb_unlock();
        xb_set_error("empty config key");
        return -1;
    }
    if (!val_ptr) {
        if (val_len > 0u) {
            xb_unlock();
            xb_set_error("null config value for non-zero length");
            return -1;
        }
        val_ptr = g_empty_byte;
    }
    int32_t rc = h->set_config(
        flags,
        (uint64_t)(uintptr_t)key_ptr,
        (uint64_t)key_len,
        (uint64_t)(uintptr_t)val_ptr,
        (uint64_t)val_len);
    xb_unlock();
    return rc;
}

int32_t xb_marrow_init(uint64_t handle, uint64_t frame_ptr) {
    xb_clear_error();
    xb_lock();
    size_t slot_idx = 0u;
    if (!xb_handle_locked(handle, &slot_idx)) {
        xb_unlock();
        xb_set_error("invalid, stale, or closed runtime handle");
        return -1;
    }
    XbMarrowHandle *h = &g_handles[slot_idx].handle;
    if (h->initialized || g_active_initialized_handle != 0u) {
        int same = (g_active_initialized_handle == handle);
        xb_unlock();
        xb_set_error(same ? "marrow runtime already initialized"
                          : "another marrow runtime is already initialized");
        return -1;
    }
    /* Dedicated server bridge is always headless: gl_loader = 0. */
    int32_t rc = h->init(frame_ptr, 0u);
    if (rc != 0) {
        xb_unlock();
        char msg[128];
        snprintf(msg, sizeof(msg), "marrow_init returned %d", (int)rc);
        xb_set_error(msg);
        return rc;
    }
    h->initialized = 1;
    g_active_initialized_handle = handle;
    xb_unlock();
    return 0;
}

int64_t xb_marrow_mmap_clot(
    uint64_t handle,
    uint64_t slot,
    const uint8_t *path_ptr,
    size_t path_len) {
    xb_clear_error();
    xb_lock();
    size_t slot_idx = 0u;
    if (!xb_handle_locked(handle, &slot_idx)) {
        xb_unlock();
        xb_set_error("invalid, stale, or closed runtime handle");
        return -1;
    }
    XbMarrowHandle *h = &g_handles[slot_idx].handle;
    if (!path_ptr || path_len == 0u) {
        xb_unlock();
        xb_set_error("empty clot path");
        return -1;
    }
    int64_t rc = h->mmap_clot(slot, (uint64_t)(uintptr_t)path_ptr, (uint64_t)path_len);
    xb_unlock();
    return rc;
}

uint32_t xb_marrow_dispatch(uint64_t handle, uint64_t frame_ptr, uint64_t hook_bit) {
    xb_clear_error();
    xb_lock();
    size_t slot_idx = 0u;
    if (!xb_handle_locked(handle, &slot_idx)) {
        xb_unlock();
        xb_set_error("invalid, stale, or closed runtime handle");
        return 0u;
    }
    XbMarrowSlot *slot = &g_handles[slot_idx];
    if (!slot->handle.initialized || slot->closing) {
        xb_unlock();
        xb_set_error(slot->closing ? "runtime handle is closing"
                                   : "runtime handle is not initialized");
        return 0u;
    }
    MarrowDispatchFn dispatch_fn = slot->handle.dispatch;
    slot->in_flight++;
    /* Invoke dispatch outside g_marrow_lock so synchronous host SyncOp
     * upcalls can re-enter loader APIs without self-deadlocking.  The
     * in_flight counter keeps close from racing shutdown against dispatch. */
    xb_unlock();
    uint32_t result = dispatch_fn(frame_ptr, hook_bit);
    xb_lock();
    slot->in_flight--;
    xb_unlock();
    return result;
}

int64_t xb_marrow_query(
    uint64_t handle,
    uint64_t kind,
    uint64_t arg,
    uint8_t *out_buf,
    size_t out_len) {
    xb_clear_error();
    xb_lock();
    size_t slot_idx = 0u;
    if (!xb_handle_locked(handle, &slot_idx)) {
        xb_unlock();
        xb_set_error("invalid, stale, or closed runtime handle");
        return -1;
    }
    XbMarrowHandle *h = &g_handles[slot_idx].handle;
    if (out_len > 0u && !out_buf) {
        xb_unlock();
        xb_set_error("null query output buffer");
        return -1;
    }
    uint64_t out_ptr = (out_len == 0u) ? 0u : (uint64_t)(uintptr_t)out_buf;
    int64_t rc = h->query(kind, arg, out_ptr, (uint64_t)out_len);
    xb_unlock();
    return rc;
}

int32_t xb_marrow_poll_control(uint64_t handle, uint64_t frame_ptr) {
    xb_clear_error();
    xb_lock();
    size_t slot_idx = 0u;
    if (!xb_handle_locked(handle, &slot_idx)) {
        xb_unlock();
        xb_set_error("invalid, stale, or closed runtime handle");
        return -1;
    }
    XbMarrowHandle *h = &g_handles[slot_idx].handle;
    int32_t rc = h->poll_control(frame_ptr);
    xb_unlock();
    return rc;
}

static void *xb_arena_alloc(size_t bytes) {
    if (bytes == 0u || bytes > (size_t)XB_MARROW_ARENA_MAX_BYTES) {
        return NULL;
    }
    size_t rounded = (bytes + (XB_MARROW_ARENA_ALIGN - 1u)) &
        ~(size_t)(XB_MARROW_ARENA_ALIGN - 1u);
#ifdef _WIN32
    return _aligned_malloc(rounded, XB_MARROW_ARENA_ALIGN);
#else
    void *ptr = NULL;
    if (posix_memalign(&ptr, XB_MARROW_ARENA_ALIGN, rounded) != 0) {
        return NULL;
    }
    return ptr;
#endif
}

static void xb_arena_free(void *ptr) {
    if (!ptr) {
        return;
    }
#ifdef _WIN32
    _aligned_free(ptr);
#else
    free(ptr);
#endif
}

uint64_t xb_marrow_alloc_arena(uint64_t bytes) {
    xb_clear_error();
    if (bytes == 0u || bytes > (uint64_t)XB_MARROW_ARENA_MAX_BYTES) {
        xb_set_error("invalid arena size");
        return 0u;
    }
    xb_lock();
    size_t slot = XB_MARROW_MAX_REGIONS;
    for (size_t i = 0u; i < XB_MARROW_MAX_REGIONS; i++) {
        if (g_regions[i].base == NULL) {
            slot = i;
            break;
        }
    }
    if (slot == XB_MARROW_MAX_REGIONS) {
        xb_unlock();
        xb_set_error("too many live marrow arenas");
        return 0u;
    }
    void *mem = xb_arena_alloc((size_t)bytes);
    if (!mem) {
        xb_unlock();
        xb_set_error("out of memory allocating marrow arena");
        return 0u;
    }
    memset(mem, 0, (size_t)bytes);
    g_regions[slot].base = (uint8_t *)mem;
    g_regions[slot].size = (size_t)bytes;
    uint64_t addr = (uint64_t)(uintptr_t)mem;
    xb_unlock();
    return addr;
}

void xb_marrow_free_arena(uint64_t ptr) {
    if (ptr == 0u) {
        return;
    }
    xb_clear_error();
    xb_lock();
    for (size_t i = 0u; i < XB_MARROW_MAX_REGIONS; i++) {
        if (g_regions[i].base == (uint8_t *)(uintptr_t)ptr) {
            void *base = g_regions[i].base;
            g_regions[i].base = NULL;
            g_regions[i].size = 0u;
            xb_unlock();
            xb_arena_free(base);
            return;
        }
    }
    xb_unlock();
    xb_set_error("arena pointer does not belong to a live region");
}

static int xb_region_contains_locked(uint64_t addr, size_t len, XbArenaRegion *out) {
    if (addr == 0u) {
        return 0;
    }
    for (size_t i = 0u; i < XB_MARROW_MAX_REGIONS; i++) {
        uint8_t *base = g_regions[i].base;
        size_t size = g_regions[i].size;
        if (!base || size == 0u) {
            continue;
        }
        uint64_t base_addr = (uint64_t)(uintptr_t)base;
        if (addr < base_addr) {
            continue;
        }
        uint64_t off = addr - base_addr;
        if (off > (uint64_t)size) {
            continue;
        }
        if ((uint64_t)len > (uint64_t)size - off) {
            continue;
        }
        if (out) {
            *out = g_regions[i];
        }
        return 1;
    }
    return 0;
}

uint64_t xb_marrow_read_bytes(uint64_t addr, uint8_t *dst, size_t dst_len) {
    xb_clear_error();
    if (dst_len == 0u) {
        return 0u;
    }
    if (!dst) {
        xb_set_error("null destination for arena read");
        return 0u;
    }
    xb_lock();
    if (!xb_region_contains_locked(addr, dst_len, NULL)) {
        xb_unlock();
        xb_set_error("arena read out of bounds");
        return 0u;
    }
    memmove(dst, (const void *)(uintptr_t)addr, dst_len);
    xb_unlock();
    return (uint64_t)dst_len;
}

uint64_t xb_marrow_write_bytes(uint64_t addr, const uint8_t *src, size_t src_len) {
    xb_clear_error();
    if (src_len == 0u) {
        return 0u;
    }
    if (!src) {
        xb_set_error("null source for arena write");
        return 0u;
    }
    xb_lock();
    if (!xb_region_contains_locked(addr, src_len, NULL)) {
        xb_unlock();
        xb_set_error("arena write out of bounds");
        return 0u;
    }
    memmove((void *)(uintptr_t)addr, src, src_len);
    xb_unlock();
    return (uint64_t)src_len;
}

uint64_t xb_marrow_atomic_load_u64(uint64_t addr) {
    xb_clear_error();
    xb_lock();
    if ((addr & 7u) != 0u || !xb_region_contains_locked(addr, 8u, NULL)) {
        xb_unlock();
        xb_set_error("arena atomic load out of bounds or misaligned");
        return 0u;
    }
    _Atomic uint64_t *p = (_Atomic uint64_t *)(uintptr_t)addr;
    uint64_t value = atomic_load_explicit(p, memory_order_acquire);
    xb_unlock();
    return value;
}

int32_t xb_marrow_atomic_store_u64(uint64_t addr, uint64_t val) {
    xb_clear_error();
    xb_lock();
    if ((addr & 7u) != 0u || !xb_region_contains_locked(addr, 8u, NULL)) {
        xb_unlock();
        xb_set_error("arena atomic store out of bounds or misaligned");
        return -1;
    }
    _Atomic uint64_t *p = (_Atomic uint64_t *)(uintptr_t)addr;
    atomic_store_explicit(p, val, memory_order_release);
    xb_unlock();
    return 0;
}

uint64_t xb_marrow_last_error(uint8_t *out, size_t out_len) {
    if (!out || out_len == 0u) {
        return 0u;
    }
    size_t n = strlen(g_last_error);
    if (n > out_len) {
        n = out_len;
    }
    if (n > 0u) {
        memcpy(out, g_last_error, n);
    }
    return (uint64_t)n;
}

/* -------------------------------------------------------------------------
 * CFG_HOST_SYNC_CALL callback (Marrow 0.3.29 FfmNativeBackend ABI)
 *
 * Marrow publishes the C-ABI address of `xb_marrow_host_sync_cb` through
 * `marrow.host_sync_call`.  Each synchronous server-thread upcall arrives as
 * `int32_t fn(int32_t op, uint64_t in_addr, int32_t in_len,
 *            uint64_t out_addr, int32_t out_cap)`.
 *
 * The callback copies the bounded request into thread-local scratch, invokes
 * the thread-local handler function pointer registered by
 * `xb_marrow_set_active_sync_hook` directly, and copies the stored thread-local
 * response into `out_addr` up to `out_cap`.  Direct dispatch avoids a strong
 * external C symbol on Windows and removes the old indirect trampoline.
 * ------------------------------------------------------------------------- */

typedef int32_t (*MarrowSyncHookFn)(
    uint64_t ctx,
    int32_t op,
    const uint8_t *req_ptr,
    size_t req_len);

typedef struct XbMarrowSyncBuf {
    uint8_t *buf;
    size_t len;
    size_t cap;
} XbMarrowSyncBuf;

static _Thread_local XbMarrowSyncBuf g_sync_resp = { NULL, 0u, 0u };
static _Thread_local uint8_t *g_sync_in = NULL;
static _Thread_local size_t g_sync_in_cap = 0u;
static _Thread_local int g_in_sync_call = 0;
static _Thread_local uint64_t g_sync_hook_fn = 0u;
static _Thread_local uint64_t g_sync_hook_ctx = 0u;

static int xb_sync_buf_reserve(uint8_t **buf, size_t *cap, size_t need) {
    if (need > (size_t)XB_MARROW_SYNC_MAX_BYTES) {
        return 0;
    }
    if (need <= *cap && *buf != NULL) {
        return 1;
    }
    size_t ncap = need < 256u ? 256u : need;
    uint8_t *nb = (uint8_t *)realloc(*buf, ncap);
    if (!nb) {
        return 0;
    }
    *buf = nb;
    *cap = ncap;
    return 1;
}

int32_t xb_marrow_set_sync_resp(const uint8_t *data, size_t len) {
    if (len > (size_t)XB_MARROW_SYNC_MAX_BYTES) {
        g_sync_resp.len = 0u;
        return -1;
    }
    if (len == 0u) {
        g_sync_resp.len = 0u;
        return 0;
    }
    if (!data) {
        g_sync_resp.len = 0u;
        return -1;
    }
    if (!xb_sync_buf_reserve(&g_sync_resp.buf, &g_sync_resp.cap, len)) {
        g_sync_resp.len = 0u;
        return -1;
    }
    memcpy(g_sync_resp.buf, data, len);
    g_sync_resp.len = len;
    return (int32_t)len;
}

static int32_t xb_marrow_host_sync_cb(
    int32_t op,
    uint64_t in_addr,
    int32_t in_len,
    uint64_t out_addr,
    int32_t out_cap) {
    if (op < 0) {
        return -1;
    }
    if (in_len < 0 || out_cap < 0
        || in_len > (int32_t)XB_MARROW_SYNC_MAX_BYTES
        || out_cap > (int32_t)XB_MARROW_SYNC_MAX_BYTES) {
        return -1;
    }
    if ((in_len > 0 && in_addr == 0u) || (out_cap > 0 && out_addr == 0u)) {
        return -1;
    }
    if (g_in_sync_call != 0) {
        return -1;
    }
    g_in_sync_call = 1;
    g_sync_resp.len = 0u;

    const uint8_t *req_ptr = g_empty_byte;
    size_t req_len = (size_t)in_len;
    if (req_len > 0u) {
        if (!xb_sync_buf_reserve(&g_sync_in, &g_sync_in_cap, req_len)) {
            g_in_sync_call = 0;
            return -1;
        }
        memcpy(g_sync_in, (const void *)(uintptr_t)in_addr, req_len);
        req_ptr = g_sync_in;
    }

    int32_t trc = -1;
    if (g_sync_hook_fn != 0u) {
        MarrowSyncHookFn hook = (MarrowSyncHookFn)(uintptr_t)g_sync_hook_fn;
        trc = hook(g_sync_hook_ctx, op, req_ptr, req_len);
    }

    int32_t result = -1;
    if (trc == 0) {
        size_t rlen = g_sync_resp.len;
        if (rlen <= (size_t)out_cap) {
            if (rlen > 0u) {
                memcpy((void *)(uintptr_t)out_addr, g_sync_resp.buf, rlen);
            }
            result = (int32_t)rlen;
        }
    }
    g_sync_resp.len = 0u;
    g_in_sync_call = 0;
    return result;
}

uint64_t xb_marrow_sync_cb_addr(void) {
    return (uint64_t)(uintptr_t)&xb_marrow_host_sync_cb;
}

/* Test-only helpers below exercise the production callback path without a
 * loaded Marrow runtime.  `xb_marrow_test_invoke_sync_cb` is a minimal bounds-
 * checked invoker around `xb_marrow_host_sync_cb`; the echo/reenter callbacks
 * are pure in-memory functions that only read bounded caller slices and write
 * to the thread-local response buffer (no file, network, or arbitrary pointer
 * access).  They are pair-named `_test_` and are not used by host callbacks. */
static int32_t xb_marrow_test_sync_echo_cb(
    uint64_t ctx,
    int32_t op,
    const uint8_t *req_ptr,
    size_t req_len);
static int32_t xb_marrow_test_sync_reenter_cb(
    uint64_t ctx,
    int32_t op,
    const uint8_t *req_ptr,
    size_t req_len);

int32_t xb_marrow_test_invoke_sync_cb(
    uint32_t op,
    const uint8_t *in_ptr,
    size_t in_len,
    uint8_t *out_ptr,
    size_t out_len) {
    if (in_len > (size_t)0x7FFFFFFFu || out_len > (size_t)0x7FFFFFFFu) {
        return -1;
    }
    return xb_marrow_host_sync_cb(
        (int32_t)op,
        (uint64_t)(uintptr_t)in_ptr,
        (int32_t)in_len,
        (uint64_t)(uintptr_t)out_ptr,
        (int32_t)out_len);
}

static int32_t xb_marrow_test_sync_echo_cb(
    uint64_t ctx,
    int32_t op,
    const uint8_t *req_ptr,
    size_t req_len) {
    if (op < 0 || req_len == 0u) {
        return -1;
    }
    uint8_t out[1 + 8 + 256];
    if (req_len > 256u) {
        return -1;
    }
    out[0] = 0xA5u;
    for (size_t i = 0u; i < 8u; i++) {
        out[1u + i] = (uint8_t)((ctx >> (i * 8u)) & 0xFFu);
    }
    if (req_len > 0u && req_ptr) {
        memcpy(out + 9u, req_ptr, req_len);
    }
    if (xb_marrow_set_sync_resp(out, 9u + req_len) < 0) {
        return -1;
    }
    return 0;
}

static int32_t xb_marrow_test_sync_reenter_cb(
    uint64_t ctx,
    int32_t op,
    const uint8_t *req_ptr,
    size_t req_len) {
    (void)ctx;
    (void)op;
    uint8_t nested_out[16];
    int32_t nested_rc = xb_marrow_test_invoke_sync_cb(
        34u, /* SYNC_OP_ENTITY_EYE_HEIGHT */
        req_ptr,
        req_len,
        nested_out,
        sizeof(nested_out));
    uint8_t out[4];
    out[0] = (uint8_t)(nested_rc & 0xFF);
    out[1] = (uint8_t)((nested_rc >> 8) & 0xFF);
    out[2] = (uint8_t)((nested_rc >> 16) & 0xFF);
    out[3] = (uint8_t)((nested_rc >> 24) & 0xFF);
    if (xb_marrow_set_sync_resp(out, sizeof(out)) < 0) {
        return -1;
    }
    return 0;
}

uint64_t xb_marrow_test_sync_echo_addr(void) {
    return (uint64_t)(uintptr_t)&xb_marrow_test_sync_echo_cb;
}

uint64_t xb_marrow_test_sync_reenter_addr(void) {
    return (uint64_t)(uintptr_t)&xb_marrow_test_sync_reenter_cb;
}

int32_t xb_marrow_set_active_sync_hook(uint64_t fn_ptr, uint64_t ctx) {
    if (fn_ptr == 0u) {
        g_sync_hook_fn = 0u;
        g_sync_hook_ctx = 0u;
        return 0;
    }
    if (g_sync_hook_fn != 0u) {
        return -1;
    }
    g_sync_hook_fn = fn_ptr;
    g_sync_hook_ctx = ctx;
    return 0;
}

uint64_t xb_marrow_active_sync_hook_fn(void) {
    return g_sync_hook_fn;
}

uint64_t xb_marrow_active_sync_hook_ctx(void) {
    return g_sync_hook_ctx;
}
