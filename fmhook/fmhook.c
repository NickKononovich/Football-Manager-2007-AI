/*
 * fmhook — прослойка вместо dbghelp.dll для FM2007 (x86).
 *
 * fm.exe грузит dbghelp.dll из своей папки. Мы кладём туда себя, а настоящую
 * библиотеку переименовываем в dbghelp_orig.dll: все 176 функций пересылаются
 * ей через таблицу экспорта (см. build/exports.h, генерирует gen_def.py).
 *
 * v0.1: лог, HTTP на 127.0.0.1 (первый свободный порт 8706..8715),
 *   GET /ping            — жив ли хук, pid, порт, база модуля
 *   GET /mem?addr=&len=  — чтение памяти своего процесса (≤ 4096 байт), для исследования
 * v0.2: исследование памяти по RTTI (только чтение):
 *   GET /classes?filter=CLUB         — имена классов из RTTI
 *   GET /objects?class=CLUB&limit=N  — объекты класса в куче (по указателю на vftable)
 *   GET /rtti?addr=0x...             — класс объекта по адресу
 *   GET /scan?str=..&enc=utf16|cp1251|ascii | ?hex=..  — поиск байтов в памяти
 * Записи в память и вызовов функций игры пока нет.
 */
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <stdio.h>
#include <stdarg.h>
#include <string.h>
#include <stdlib.h>
#include "exports.h"

#define FMHOOK_VERSION "0.8.2"
#define PORT_FIRST 8706
#define PORT_LAST 8715

static HMODULE g_self;
static CRITICAL_SECTION g_log_cs;
static FILE *g_log;
static int g_port;
static DWORD g_start_tick;

static void log_open(void)
{
    char path[MAX_PATH];
    char *slash;
    GetModuleFileNameA(NULL, path, MAX_PATH);
    slash = strrchr(path, '\\');
    if (slash) strcpy(slash + 1, "fmhook.log");
    g_log = fopen(path, "a");
}

static void logf(const char *fmt, ...)
{
    va_list ap;
    SYSTEMTIME t;
    if (!g_log) return;
    EnterCriticalSection(&g_log_cs);
    GetLocalTime(&t);
    fprintf(g_log, "%04d-%02d-%02d %02d:%02d:%02d.%03d [%lu] ", t.wYear, t.wMonth, t.wDay,
            t.wHour, t.wMinute, t.wSecond, t.wMilliseconds, GetCurrentProcessId());
    va_start(ap, fmt);
    vfprintf(g_log, fmt, ap);
    va_end(ap);
    fputc('\n', g_log);
    fflush(g_log);
    LeaveCriticalSection(&g_log_cs);
}

static void send_all(SOCKET s, const char *buf, int len)
{
    while (len > 0) {
        int n = send(s, buf, len, 0);
        if (n <= 0) return;
        buf += n;
        len -= n;
    }
}

static void reply(SOCKET s, int code, const char *body)
{
    char head[256];
    int blen = (int)strlen(body);
    int hlen = _snprintf(head, sizeof head,
        "HTTP/1.1 %d %s\r\nContent-Type: application/json; charset=utf-8\r\n"
        "Content-Length: %d\r\nConnection: close\r\nCache-Control: no-store\r\n\r\n",
        code, code == 200 ? "OK" : code == 400 ? "Bad Request" : "Not Found", blen);
    send_all(s, head, hlen);
    send_all(s, body, blen);
}

/* значение параметра из query: "addr=0x1234&len=16" */
static int query_param(const char *q, const char *name, char *out, int outsz)
{
    size_t nl = strlen(name);
    while (q && *q) {
        if (strncmp(q, name, nl) == 0 && q[nl] == '=') {
            const char *v = q + nl + 1;
            int i = 0;
            while (v[i] && v[i] != '&' && i < outsz - 1) { out[i] = v[i]; i++; }
            out[i] = 0;
            return 1;
        }
        q = strchr(q, '&');
        if (q) q++;
    }
    return 0;
}

static int readable(const void *p, size_t len)
{
    MEMORY_BASIC_INFORMATION mbi;
    const char *cur = (const char *)p, *end = (const char *)p + len;
    while (cur < end) {
        DWORD prot;
        if (!VirtualQuery(cur, &mbi, sizeof mbi) || mbi.State != MEM_COMMIT) return 0;
        prot = mbi.Protect & 0xff;
        if (prot == PAGE_NOACCESS || prot == PAGE_EXECUTE || (mbi.Protect & PAGE_GUARD)) return 0;
        cur = (const char *)mbi.BaseAddress + mbi.RegionSize;
    }
    return 1;
}

static void handle_mem(SOCKET s, const char *query)
{
    char a[32], l[32];
    unsigned long addr, len, i;
    char *body, *p;
    if (!query_param(query, "addr", a, sizeof a)) { reply(s, 400, "{\"error\":\"need addr\"}"); return; }
    addr = strtoul(a, NULL, 0);
    len = query_param(query, "len", l, sizeof l) ? strtoul(l, NULL, 0) : 64;
    if (len == 0 || len > 4096) { reply(s, 400, "{\"error\":\"len must be 1..4096\"}"); return; }
    if (!readable((const void *)(uintptr_t)addr, len)) { reply(s, 400, "{\"error\":\"not readable\"}"); return; }
    body = (char *)malloc(len * 2 + 128);
    if (!body) { reply(s, 400, "{\"error\":\"oom\"}"); return; }
    p = body + sprintf(body, "{\"addr\":\"0x%08lx\",\"len\":%lu,\"hex\":\"", addr, len);
    for (i = 0; i < len; i++) p += sprintf(p, "%02x", ((const unsigned char *)(uintptr_t)addr)[i]);
    strcpy(p, "\"}");
    reply(s, 200, body);
    free(body);
}

/* ---------- растущий буфер для JSON ---------- */
typedef struct { char *p; size_t n, cap; } sbuf;
static void sb_printf(sbuf *b, const char *fmt, ...)
{
    va_list ap;
    int need;
    for (;;) {
        size_t room = b->cap - b->n;
        va_start(ap, fmt);
        need = _vsnprintf(b->p + b->n, room, fmt, ap);
        va_end(ap);
        if (need >= 0 && (size_t)need < room) { b->n += need; return; }
        b->cap = b->cap * 2 + 4096;
        b->p = (char *)realloc(b->p, b->cap);
        if (!b->p) { b->n = b->cap = 0; return; }
    }
}
static void sb_init(sbuf *b) { b->cap = 8192; b->n = 0; b->p = (char *)malloc(b->cap); b->p[0] = 0; }
static void sb_json_str(sbuf *b, const char *s)
{
    sb_printf(b, "\"");
    for (; *s; s++) {
        unsigned char ch = (unsigned char)*s;
        if (ch == '"' || ch == '\\') sb_printf(b, "\\%c", ch);
        else if (ch < 0x20 || ch >= 0x7f) sb_printf(b, "\\u%04x", ch);
        else sb_printf(b, "%c", ch);
    }
    sb_printf(b, "\"");
}

/* ---------- секции fm.exe ---------- */
typedef struct { DWORD lo, hi; } range;
static range g_text, g_rdata, g_data;
static DWORD g_max_app = 0x7FFE0000;   /* верхняя граница адресов; с LAA ~0xFFFE0000 */
static void find_sections(void)
{
    BYTE *base = (BYTE *)GetModuleHandleA(NULL);
    IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)(base + ((IMAGE_DOS_HEADER *)base)->e_lfanew);
    IMAGE_SECTION_HEADER *s = IMAGE_FIRST_SECTION(nt);
    int i;
    for (i = 0; i < nt->FileHeader.NumberOfSections; i++, s++) {
        range r;
        r.lo = (DWORD)(uintptr_t)base + s->VirtualAddress;
        r.hi = r.lo + s->Misc.VirtualSize;
        if (!memcmp(s->Name, ".text", 5)) g_text = r;
        else if (!memcmp(s->Name, ".rdata", 6)) g_rdata = r;
        else if (!memcmp(s->Name, ".data", 5)) g_data = r;
    }
}
#define INR(r, a) ((DWORD)(a) >= (r).lo && (DWORD)(a) < (r).hi)

/* имя класса объекта по RTTI: obj -> vftable -> COL -> TypeDescriptor */
static const char *rtti_name(DWORD obj)
{
    const char *name = NULL;
    __try {
        DWORD vt = *(DWORD *)(uintptr_t)obj, col, td;
        if (!INR(g_rdata, vt)) return NULL;
        col = ((DWORD *)(uintptr_t)vt)[-1];
        if (!INR(g_rdata, col) || *(DWORD *)(uintptr_t)col != 0) return NULL;
        td = ((DWORD *)(uintptr_t)col)[3];
        if (!INR(g_data, td)) return NULL;
        name = (const char *)(uintptr_t)(td + 8);
        if (name[0] != '.' || name[1] != '?' || name[2] != 'A') return NULL;
    } __except (EXCEPTION_EXECUTE_HANDLER) { return NULL; }
    return name;
}

/* все vftable класса: TypeDescriptor в .data -> COL в .rdata -> указатель на COL перед vftable */
static int find_vtables_ex(const char *cls, DWORD *out, DWORD *offs, int max);
static int find_vtables(const char *cls, DWORD *out, int max) { return find_vtables_ex(cls, out, NULL, max); }
/* offs[i] — смещение подобъекта (COL.offset); 0 = vftable самого объекта */
static int find_vtables_ex(const char *cls, DWORD *out, DWORD *offs, int max)
{
    char mangled[256];
    int kinds, n = 0;
    for (kinds = 0; kinds < 2 && n < max; kinds++) {
        DWORD td = 0, a, c;
        size_t ml;
        _snprintf(mangled, sizeof mangled, kinds ? ".?AU%s@@" : ".?AV%s@@", cls);
        ml = strlen(mangled) + 1;
        for (a = g_data.lo; a + ml < g_data.hi; a++)
            if (*(char *)(uintptr_t)a == '.' && !memcmp((void *)(uintptr_t)a, mangled, ml)) { td = a - 8; break; }
        if (!td) continue;
        for (c = g_rdata.lo; c + 20 <= g_rdata.hi && n < max; c += 4) {
            DWORD p;
            if (*(DWORD *)(uintptr_t)c != 0 || ((DWORD *)(uintptr_t)c)[3] != td) continue;
            for (p = g_rdata.lo; p + 8 <= g_rdata.hi && n < max; p += 4)
                if (*(DWORD *)(uintptr_t)p == c) {
                    if (offs) offs[n] = ((DWORD *)(uintptr_t)c)[1];
                    out[n++] = p + 4;
                }
        }
    }
    return n;
}

typedef int (*region_cb)(BYTE *lo, BYTE *hi, void *ctx); /* вернуть 0 — стоп */
static void walk_regions(int include_image, region_cb cb, void *ctx)
{
    BYTE *a = (BYTE *)0x10000;
    MEMORY_BASIC_INFORMATION mbi;
    NT_TIB *tib = (NT_TIB *)NtCurrentTeb();   /* стек этого потока (сервера) не сканируем: там наши же переменные */
    BYTE *stk_lo = (BYTE *)tib->StackLimit, *stk_hi = (BYTE *)tib->StackBase;
    while ((DWORD)(uintptr_t)a < g_max_app && VirtualQuery(a, &mbi, sizeof mbi)) {
        BYTE *next = (BYTE *)mbi.BaseAddress + mbi.RegionSize;
        DWORD prot = mbi.Protect & 0xff;
        int ok = (next <= stk_lo || (BYTE *)mbi.BaseAddress >= stk_hi) &&
                 mbi.State == MEM_COMMIT && !(mbi.Protect & PAGE_GUARD) &&
                 (prot == PAGE_READWRITE || prot == PAGE_READONLY || prot == PAGE_EXECUTE_READ ||
                  prot == PAGE_EXECUTE_READWRITE || prot == PAGE_WRITECOPY) &&
                 (mbi.Type == MEM_PRIVATE || (include_image && mbi.Type == MEM_IMAGE));
        if (ok) {
            int go = 1;
            __try { go = cb((BYTE *)mbi.BaseAddress, next, ctx); }
            __except (EXCEPTION_EXECUTE_HANDLER) { go = 1; }
            if (!go) return;
        }
        a = next;
    }
}

typedef struct { DWORD *vt; int nvt; sbuf *b; int limit, found; } obj_ctx;
static int obj_cb(BYTE *lo, BYTE *hi, void *vctx)
{
    obj_ctx *x = (obj_ctx *)vctx;
    DWORD *p;
    for (p = (DWORD *)lo; (BYTE *)(p + 1) <= hi; p++) {
        int i;
        DWORD v = *p;
        if (!INR(g_rdata, v)) continue;
        for (i = 0; i < x->nvt; i++) if (v == x->vt[i]) {
            if (x->found < x->limit) sb_printf(x->b, "%s\"0x%08lx\"", x->found ? "," : "", (unsigned long)(uintptr_t)p);
            x->found++;
            break;
        }
    }
    return 1;
}

typedef struct { const BYTE *pat; size_t len; sbuf *b; int limit, found; } scan_ctx;
static int scan_cb(BYTE *lo, BYTE *hi, void *vctx)
{
    scan_ctx *x = (scan_ctx *)vctx;
    BYTE *p;
    for (p = lo; p + x->len <= hi; p++) {
        if (*p != x->pat[0] || memcmp(p, x->pat, x->len)) continue;
        if (x->found < x->limit) sb_printf(x->b, "%s\"0x%08lx\"", x->found ? "," : "", (unsigned long)(uintptr_t)p);
        x->found++;
        if (x->found >= x->limit) return 0;
    }
    return 1;
}

static int url_decode(const char *in, char *out, int outsz)
{
    int n = 0;
    while (*in && n < outsz - 1) {
        if (*in == '%' && in[1] && in[2]) { char h[3] = {in[1], in[2], 0}; out[n++] = (char)strtol(h, NULL, 16); in += 3; }
        else if (*in == '+') { out[n++] = ' '; in++; }
        else out[n++] = *in++;
    }
    out[n] = 0;
    return n;
}

static void handle_rtti(SOCKET s, const char *q)
{
    char a[32];
    const char *nm;
    sbuf b;
    if (!query_param(q, "addr", a, sizeof a)) { reply(s, 400, "{\"error\":\"need addr\"}"); return; }
    nm = rtti_name(strtoul(a, NULL, 0));
    sb_init(&b);
    sb_printf(&b, "{\"addr\":\"%s\",\"class\":", a);
    if (nm) sb_json_str(&b, nm); else sb_printf(&b, "null");
    sb_printf(&b, "}");
    reply(s, 200, b.p);
    free(b.p);
}

static void handle_objects(SOCKET s, const char *q)
{
    char cls[200], lim[16];
    DWORD vt[64];
    obj_ctx x;
    sbuf b;
    int i;
    {
        char raw[200];
        DWORD offs[64];
        int all, j, k = 0;
        if (!query_param(q, "class", raw, sizeof raw)) { reply(s, 400, "{\"error\":\"need class\"}"); return; }
        url_decode(raw, cls, sizeof cls);
        all = query_param(q, "all", lim, sizeof lim) && lim[0] == '1';
        x.nvt = find_vtables_ex(cls, vt, offs, 64);
        /* по умолчанию — только vftable с COL.offset == 0: это начало объекта */
        if (!all) {
            for (j = 0; j < x.nvt; j++) if (offs[j] == 0) vt[k++] = vt[j];
            x.nvt = k;
        }
    }
    x.vt = vt;
    x.limit = query_param(q, "limit", lim, sizeof lim) ? atoi(lim) : 200;
    x.found = 0;
    sb_init(&b);
    x.b = &b;
    sb_printf(&b, "{\"class\":");
    sb_json_str(&b, cls);
    sb_printf(&b, ",\"vtables\":[");
    for (i = 0; i < x.nvt; i++) sb_printf(&b, "%s\"0x%08lx\"", i ? "," : "", (unsigned long)vt[i]);
    sb_printf(&b, "],\"objects\":[");
    if (x.nvt) walk_regions(0, obj_cb, &x);
    sb_printf(&b, "],\"total\":%d}", x.found);
    reply(s, 200, b.p);
    free(b.p);
}

static void handle_scan(SOCKET s, const char *q)
{
    char raw[600], txt[300], lim[16], enc[16];
    BYTE pat[600];
    size_t len = 0;
    scan_ctx x;
    sbuf b;
    if (query_param(q, "hex", raw, sizeof raw)) {
        size_t i, hl = strlen(raw);
        for (i = 0; i + 1 < hl && len < sizeof pat; i += 2) { char h[3] = {raw[i], raw[i + 1], 0}; pat[len++] = (BYTE)strtol(h, NULL, 16); }
    } else if (query_param(q, "str", raw, sizeof raw)) {
        int tl = url_decode(raw, txt, sizeof txt);
        if (query_param(q, "enc", enc, sizeof enc) && !strcmp(enc, "utf16")) {
            WCHAR w[300];
            int wl = MultiByteToWideChar(CP_UTF8, 0, txt, tl, w, 300);
            memcpy(pat, w, wl * 2);
            len = wl * 2;
        } else if (query_param(q, "enc", enc, sizeof enc) && !strcmp(enc, "cp1251")) {
            WCHAR w[300];
            int wl = MultiByteToWideChar(CP_UTF8, 0, txt, tl, w, 300);
            len = WideCharToMultiByte(1251, 0, w, wl, (char *)pat, sizeof pat, NULL, NULL);
        } else { memcpy(pat, txt, tl); len = tl; }
    }
    if (!len) { reply(s, 400, "{\"error\":\"need hex= or str=\"}"); return; }
    x.pat = pat; x.len = len; x.found = 0;
    x.limit = query_param(q, "limit", lim, sizeof lim) ? atoi(lim) : 100;
    sb_init(&b);
    x.b = &b;
    sb_printf(&b, "{\"len\":%u,\"hits\":[", (unsigned)len);
    walk_regions(1, scan_cb, &x);
    sb_printf(&b, "],\"total\":%d,\"capped\":%s}", x.found, x.found >= x.limit ? "true" : "false");
    reply(s, 200, b.p);
    free(b.p);
}

/* ---------- окно игры, главный поток, ввод сообщениями ---------- */
#define WM_FMHOOK (WM_APP + 0x77)
static HWND g_wnd;
static WNDPROC g_orig_proc;
static volatile LONG g_virtual;   /* 1 после первого действия через API: глушим WM_MOUSELEAVE от реального курсора */
/* 14.12: задание главному потоку живёт в куче со счётчиком ссылок (2: сервер + главный поток). При таймауте сервер
   отвечает сразу и отпускает свою ссылку; главный поток, закончив, отпускает свою — последний освобождает. arg —
   копия в куче (size байт), обратно копируется только при успехе: поздняя запись не портит стек сервера. */
typedef struct { void (*fn)(void *); void *arg; HANDLE done; volatile LONG refs; } mt_job;

static void mt_release(mt_job *j)
{
    if (InterlockedDecrement(&j->refs) == 0) { CloseHandle(j->done); free(j->arg); free(j); }
}

static BOOL CALLBACK find_wnd_cb(HWND w, LPARAM lp)
{
    DWORD pid;
    char title[128];
    GetWindowThreadProcessId(w, &pid);
    if (pid != GetCurrentProcessId() || !IsWindowVisible(w) || GetWindow(w, GW_OWNER)) return TRUE;
    GetWindowTextA(w, title, sizeof title);
    if (strstr(title, "Football Manager")) { *(HWND *)lp = w; return FALSE; }
    return TRUE;
}

static LRESULT CALLBACK fmhook_proc(HWND w, UINT m, WPARAM wp, LPARAM lp)
{
    if (m == WM_FMHOOK && lp) {
        mt_job *j = (mt_job *)lp;
        __try { j->fn(j->arg); } __except (EXCEPTION_EXECUTE_HANDLER) { logf("main-thread job crashed"); }
        SetEvent(j->done);
        mt_release(j);
        return 0;
    }
    /* «Всегда активно»: игра игнорирует мышь, когда неактивна. Движок работает в фоне,
     * поэтому сообщения о деактивации подменяем на активацию. */
    if (m == WM_ACTIVATEAPP && !wp) wp = TRUE;
    else if (m == WM_ACTIVATE && LOWORD(wp) == WA_INACTIVE) wp = MAKEWPARAM(WA_ACTIVE, HIWORD(wp));
    else if (m == WM_NCACTIVATE && !wp) wp = TRUE;
    else if (m == WM_KILLFOCUS) return 0;
    else if (m == WM_MOUSELEAVE && g_virtual) return 0;
    return CallWindowProcA(g_orig_proc, w, m, wp, lp);
}

static HWND game_window(void)
{
    HWND w = NULL;
    if (g_wnd && IsWindow(g_wnd)) return g_wnd;
    EnumWindows(find_wnd_cb, (LPARAM)&w);
    if (w) {
        g_wnd = w;
        g_orig_proc = (WNDPROC)SetWindowLongPtrA(w, GWLP_WNDPROC, (LONG_PTR)fmhook_proc);
        logf("game window 0x%p subclassed (orig proc 0x%p)", w, g_orig_proc);
        PostMessageA(w, WM_ACTIVATEAPP, TRUE, 0);
        PostMessageA(w, WM_ACTIVATE, WA_ACTIVE, 0);
        PostMessageA(w, WM_SETFOCUS, 0, 0);
    }
    return g_wnd;
}

/* выполнить fn(arg) в главном (оконном) потоке игры и дождаться; arg размером size копируется в кучу */
static int run_on_main_sz(void (*fn)(void *), void *arg, size_t size, DWORD timeout_ms)
{
    mt_job *j;
    HWND w = game_window();
    DWORD r;
    if (!w) return 0;
    j = (mt_job *)malloc(sizeof *j);
    if (!j) return 0;
    j->fn = fn; j->refs = 2;
    j->arg = malloc(size ? size : 1);
    if (!j->arg) { free(j); return 0; }
    memcpy(j->arg, arg, size);
    j->done = CreateEventA(NULL, TRUE, FALSE, NULL);
    if (!PostMessageA(w, WM_FMHOOK, 0, (LPARAM)j)) { CloseHandle(j->done); free(j->arg); free(j); return 0; }
    r = WaitForSingleObject(j->done, timeout_ms);
    if (r == WAIT_OBJECT_0) memcpy(arg, j->arg, size);
    else logf("main thread job > %lu ms: answered timeout, job continues (memory freed when done)", timeout_ms);
    mt_release(j);
    return r == WAIT_OBJECT_0;
}

#define run_on_main(fn, arg, t) run_on_main_sz((fn), (arg), sizeof *(arg), (t))

static void mt_tid(void *arg) { *(DWORD *)arg = GetCurrentThreadId(); }

static void handle_mainthread(SOCKET s)
{
    DWORD tid = 0;
    char body[200];
    int ok = run_on_main(mt_tid, &tid, 5000);
    _snprintf(body, sizeof body, "{\"ok\":%s,\"main_tid\":%lu,\"server_tid\":%lu,\"hwnd\":\"0x%p\"}",
              ok ? "true" : "false", tid, GetCurrentThreadId(), g_wnd);
    reply(s, ok ? 200 : 400, body);
}

/* Виртуальная левая кнопка: игра проверяет состояние кнопки через GetAsyncKeyState/GetKeyState
 * (в импорте fm.exe нет GetCursorPos/DirectInput). Перехватываем их в IAT fm.exe. */
static volatile LONG g_vlbutton;
static SHORT (WINAPI *real_GetAsyncKeyState)(int);
static SHORT (WINAPI *real_GetKeyState)(int);
static SHORT WINAPI my_GetAsyncKeyState(int vk)
{
    SHORT r = real_GetAsyncKeyState(vk);
    if (vk == VK_LBUTTON && g_vlbutton) r |= (SHORT)0x8000;
    return r;
}
static SHORT WINAPI my_GetKeyState(int vk)
{
    SHORT r = real_GetKeyState(vk);
    if (vk == VK_LBUTTON && g_vlbutton) r |= (SHORT)0x8000;
    return r;
}
static void *patch_iat(DWORD slot, void *fn)
{
    DWORD old;
    void *prev;
    if (!VirtualProtect((void *)(uintptr_t)slot, 4, PAGE_READWRITE, &old)) return NULL;
    prev = *(void **)(uintptr_t)slot;
    *(void **)(uintptr_t)slot = fn;
    VirtualProtect((void *)(uintptr_t)slot, 4, old, &old);
    return prev;
}
#define IAT_GetKeyState      0x01008208   /* из таблицы импорта fm.exe v7.2.1 */
#define IAT_GetAsyncKeyState 0x01008258
static void install_input_hooks(void)
{
    static LONG done;
    if (InterlockedExchange(&done, 1)) return;
    real_GetAsyncKeyState = (SHORT (WINAPI *)(int))patch_iat(IAT_GetAsyncKeyState, (void *)my_GetAsyncKeyState);
    real_GetKeyState = (SHORT (WINAPI *)(int))patch_iat(IAT_GetKeyState, (void *)my_GetKeyState);
    logf("input hooks: GetAsyncKeyState %p, GetKeyState %p", real_GetAsyncKeyState, real_GetKeyState);
}

/* 15.12 (пользователь) тестовой копии →
 * <папка fm.exe>\userdata (сейвы, тактики, расписания, дампы — в userdata\Sports Interactive\Football Manager 2007).
 * fm.exe берёт путь через SHGetSpecialFolderPathW (IAT 0x010081DC, CSIDL_PERSONAL = 5). Основную игру не трогает. */
#define IAT_SHGetSpecialFolderPathW 0x010081DC
static BOOL (WINAPI *real_SHGSFPW)(HWND, LPWSTR, int, BOOL);
static BOOL WINAPI my_SHGSFPW(HWND h, LPWSTR path, int csidl, BOOL create)
{
    /* 15.12: и AppData (CSIDL_APPDATA 0x1A) → <папка fm.exe>\appdata: настройки игры (user_data_location.xml и
     * др.) общие с основной игрой — тестовая копия получает свои, путь к данным = userdata (локально). */
    int c = csidl & 0xFF;
    if ((c == 5 || c == 0x1A) && path) {
        WCHAR p[MAX_PATH];
        DWORD n = GetModuleFileNameW(NULL, p, MAX_PATH);
        while (n && p[n - 1] != L'\\') n--;
        if (n && n + 9 < MAX_PATH) {
            lstrcpyW(p + n, c == 5 ? L"userdata" : L"appdata");
            CreateDirectoryW(p, NULL);
            lstrcpyW(path, p);
            return TRUE;
        }
    }
    return real_SHGSFPW ? real_SHGSFPW(h, path, csidl, create) : FALSE;
}
static void install_path_hook(void)
{
    real_SHGSFPW = (BOOL (WINAPI *)(HWND, LPWSTR, int, BOOL))patch_iat(IAT_SHGetSpecialFolderPathW, (void *)my_SHGSFPW);
    logf("docs path hook: SHGetSpecialFolderPathW %p -> userdata (docs), appdata (AppData)", real_SHGSFPW);
}

/* /click?x=&y=[&hold=90] — клик в клиентских координатах окна сообщениями, без реальной мыши */
static void handle_click(SOCKET s, const char *q)
{
    char a[16], b2[16], hd[16];
    int x, y, hold;
    LPARAM lp;
    HWND w = game_window();
    if (!w) { reply(s, 400, "{\"error\":\"no game window\"}"); return; }
    if (!query_param(q, "x", a, sizeof a) || !query_param(q, "y", b2, sizeof b2)) { reply(s, 400, "{\"error\":\"need x,y\"}"); return; }
    x = atoi(a); y = atoi(b2);
    hold = query_param(q, "hold", hd, sizeof hd) ? atoi(hd) : 90;
    install_input_hooks();
    InterlockedExchange(&g_virtual, 1);
    lp = MAKELPARAM(x, y);
    PostMessageA(w, WM_MOUSEMOVE, 0, lp);
    Sleep(40);
    InterlockedExchange(&g_vlbutton, 1);
    PostMessageA(w, WM_LBUTTONDOWN, MK_LBUTTON, lp);
    Sleep(hold);
    InterlockedExchange(&g_vlbutton, 0);
    PostMessageA(w, WM_LBUTTONUP, 0, lp);
    Sleep(30);
    reply(s, 200, "{\"ok\":true}");
}

/* /shot — снимок клиентской области окна игры (BMP 24 бит), без вывода окна на передний план */
static void handle_shot(SOCKET s)
{
    HWND w = game_window();
    RECT rc;
    HDC wdc, mdc;
    HBITMAP bmp;
    BITMAPINFOHEADER bi;
    BITMAPFILEHEADER bf;
    int wd, ht, stride;
    BYTE *pix;
    char head[256];
    if (!w) { reply(s, 400, "{\"error\":\"no game window\"}"); return; }
    GetClientRect(w, &rc);
    wd = rc.right; ht = rc.bottom;
    stride = ((wd * 3 + 3) / 4) * 4;
    wdc = GetDC(w);
    mdc = CreateCompatibleDC(wdc);
    bmp = CreateCompatibleBitmap(wdc, wd, ht);
    SelectObject(mdc, bmp);
    if (!PrintWindow(w, mdc, 1 | 2 /* PW_CLIENTONLY | PW_RENDERFULLCONTENT */))
        BitBlt(mdc, 0, 0, wd, ht, wdc, 0, 0, SRCCOPY);
    memset(&bi, 0, sizeof bi);
    bi.biSize = sizeof bi; bi.biWidth = wd; bi.biHeight = -ht; bi.biPlanes = 1; bi.biBitCount = 24; bi.biCompression = BI_RGB;
    pix = (BYTE *)malloc(stride * ht);
    GetDIBits(mdc, bmp, 0, ht, pix, (BITMAPINFO *)&bi, DIB_RGB_COLORS);
    memset(&bf, 0, sizeof bf);
    bf.bfType = 0x4D42;
    bf.bfOffBits = sizeof bf + sizeof bi;
    bf.bfSize = bf.bfOffBits + stride * ht;
    _snprintf(head, sizeof head, "HTTP/1.1 200 OK\r\nContent-Type: image/bmp\r\nContent-Length: %lu\r\nConnection: close\r\n\r\n",
              (unsigned long)bf.bfSize);
    send_all(s, head, (int)strlen(head));
    send_all(s, (const char *)&bf, sizeof bf);
    send_all(s, (const char *)&bi, sizeof bi);
    send_all(s, (const char *)pix, stride * ht);
    free(pix);
    DeleteObject(bmp);
    DeleteDC(mdc);
    ReleaseDC(w, wdc);
}

/* /type?text=... (UTF-8, url-encoded) — ввод текста символами WM_CHAR */
static void handle_type(SOCKET s, const char *q)
{
    char raw[600], txt[300];
    WCHAR w[300];
    int n, i;
    HWND wnd = game_window();
    if (!wnd) { reply(s, 400, "{\"error\":\"no game window\"}"); return; }
    if (!query_param(q, "text", raw, sizeof raw)) { reply(s, 400, "{\"error\":\"need text\"}"); return; }
    n = url_decode(raw, txt, sizeof txt);
    n = MultiByteToWideChar(CP_UTF8, 0, txt, n, w, 300);
    for (i = 0; i < n; i++) { PostMessageW(wnd, WM_CHAR, w[i], 1); Sleep(25); }
    reply(s, 200, "{\"ok\":true}");
}

/* /wheel?x=&y=&delta=-120 — колесо мыши в точке (логические координаты) */
static void handle_wheel(SOCKET s, const char *q)
{
    char a[16], b2[16], d[16];
    int x, y, delta;
    POINT pt;
    HWND w = game_window();
    if (!w) { reply(s, 400, "{\"error\":\"no game window\"}"); return; }
    if (!query_param(q, "x", a, sizeof a) || !query_param(q, "y", b2, sizeof b2)) { reply(s, 400, "{\"error\":\"need x,y\"}"); return; }
    x = atoi(a); y = atoi(b2);
    delta = query_param(q, "delta", d, sizeof d) ? atoi(d) : -120;
    PostMessageA(w, WM_MOUSEMOVE, 0, MAKELPARAM(x, y));
    Sleep(30);
    pt.x = x; pt.y = y;
    ClientToScreen(w, &pt);   /* WM_MOUSEWHEEL несёт экранные координаты */
    PostMessageA(w, WM_MOUSEWHEEL, MAKEWPARAM(0, (short)delta), MAKELPARAM(pt.x, pt.y));
    reply(s, 200, "{\"ok\":true}");
}

/* /drag?x1=&y1=&x2=&y2=[&steps=10] — перетаскивание с зажатой (виртуальной) левой кнопкой */
static void handle_drag(SOCKET s, const char *q)
{
    char v[4][16];
    const char *names[4] = {"x1", "y1", "x2", "y2"};
    char st[16];
    int c[4], i, steps;
    HWND w = game_window();
    if (!w) { reply(s, 400, "{\"error\":\"no game window\"}"); return; }
    for (i = 0; i < 4; i++) {
        if (!query_param(q, names[i], v[i], sizeof v[i])) { reply(s, 400, "{\"error\":\"need x1,y1,x2,y2\"}"); return; }
        c[i] = atoi(v[i]);
    }
    steps = query_param(q, "steps", st, sizeof st) ? atoi(st) : 10;
    if (steps < 1) steps = 1;
    install_input_hooks();
    InterlockedExchange(&g_virtual, 1);
    PostMessageA(w, WM_MOUSEMOVE, 0, MAKELPARAM(c[0], c[1]));
    Sleep(40);
    InterlockedExchange(&g_vlbutton, 1);
    PostMessageA(w, WM_LBUTTONDOWN, MK_LBUTTON, MAKELPARAM(c[0], c[1]));
    Sleep(120);
    for (i = 1; i <= steps; i++) {
        int x = c[0] + (c[2] - c[0]) * i / steps, y = c[1] + (c[3] - c[1]) * i / steps;
        PostMessageA(w, WM_MOUSEMOVE, MK_LBUTTON, MAKELPARAM(x, y));
        Sleep(40);
    }
    Sleep(120);
    InterlockedExchange(&g_vlbutton, 0);
    PostMessageA(w, WM_LBUTTONUP, 0, MAKELPARAM(c[2], c[3]));
    Sleep(30);
    reply(s, 200, "{\"ok\":true}");
}

/* /key?vk=0x20 — нажатие клавиши сообщениями */
static void handle_key(SOCKET s, const char *q)
{
    char a[16];
    UINT vk, sc;
    HWND w = game_window();
    if (!w) { reply(s, 400, "{\"error\":\"no game window\"}"); return; }
    if (!query_param(q, "vk", a, sizeof a)) { reply(s, 400, "{\"error\":\"need vk\"}"); return; }
    vk = (UINT)strtoul(a, NULL, 0);
    sc = MapVirtualKeyA(vk, MAPVK_VK_TO_VSC);
    PostMessageA(w, WM_KEYDOWN, vk, 1 | (sc << 16));
    Sleep(60);
    PostMessageA(w, WM_KEYUP, vk, 1 | (sc << 16) | (1u << 30) | (1u << 31));
    reply(s, 200, "{\"ok\":true}");
}

/* ---------- прямой вызов функций игры (в главном потоке) ----------
 * /call?fn=0x..&conv=thiscall|stdcall|cdecl&this=0x..&args=1,2,3  (до 6 аргументов)
 * thiscall эмулируется через __fastcall: ecx=this, edx=мусор, остальное в стеке, стек чистит вызываемый.
 * /alloc?size=256 — обнулённый буфер (для фиктивных параметров), не освобождается. */
typedef struct { DWORD fn, thisp, conv, nargs, args[8], ret, ok, pre_addr, pre_len; BYTE pre[64]; } call_job;
typedef DWORD (__fastcall *tc0)(DWORD, DWORD);
typedef DWORD (__fastcall *tc1)(DWORD, DWORD, DWORD);
typedef DWORD (__fastcall *tc2)(DWORD, DWORD, DWORD, DWORD);
typedef DWORD (__fastcall *tc3)(DWORD, DWORD, DWORD, DWORD, DWORD);
typedef DWORD (__fastcall *tc4)(DWORD, DWORD, DWORD, DWORD, DWORD, DWORD);
typedef DWORD (__fastcall *tc5)(DWORD, DWORD, DWORD, DWORD, DWORD, DWORD, DWORD);   /* 0.8.2: 0x98F4D0 (цена клуба за игрока) — ret 0x14 */
typedef DWORD (__fastcall *tc6)(DWORD, DWORD, DWORD, DWORD, DWORD, DWORD, DWORD, DWORD);
typedef DWORD (__fastcall *tc7)(DWORD, DWORD, DWORD, DWORD, DWORD, DWORD, DWORD, DWORD, DWORD);
typedef DWORD (__fastcall *tc8)(DWORD, DWORD, DWORD, DWORD, DWORD, DWORD, DWORD, DWORD, DWORD, DWORD);   /* 0.8.1: 0x9B9100 (запрос зарплаты) — 8 аргументов */
typedef DWORD (__stdcall *sc0)(void);
typedef DWORD (__stdcall *sc1)(DWORD);
typedef DWORD (__stdcall *sc2)(DWORD, DWORD);
typedef DWORD (__stdcall *sc3)(DWORD, DWORD, DWORD);
typedef DWORD (__stdcall *sc4)(DWORD, DWORD, DWORD, DWORD);
typedef DWORD (__cdecl *cc0)(void);
typedef DWORD (__cdecl *cc1)(DWORD);
typedef DWORD (__cdecl *cc2)(DWORD, DWORD);
typedef DWORD (__cdecl *cc3)(DWORD, DWORD, DWORD);
typedef DWORD (__cdecl *cc4)(DWORD, DWORD, DWORD, DWORD);

/* 0.8.1: где именно упал вызов — адрес команды, адрес данных и кто вызывал (адреса возврата из кода игры на стеке) */
static DWORD g_crash[12];
static int crash_filter(EXCEPTION_POINTERS *ep)
{
    DWORD *sp = (DWORD *)(uintptr_t)ep->ContextRecord->Esp;
    int i, n = 3;
    memset(g_crash, 0, sizeof g_crash);
    g_crash[0] = ep->ContextRecord->Eip;
    g_crash[1] = ep->ExceptionRecord->NumberParameters > 1 ? (DWORD)ep->ExceptionRecord->ExceptionInformation[1] : 0;
    g_crash[2] = ep->ContextRecord->Ecx;
    for (i = 0; i < 600 && n < 12; i++) {
        if (IsBadReadPtr(sp + i, 4)) break;
        if (sp[i] >= 0x00401000 && sp[i] < 0x01000000) g_crash[n++] = sp[i];
    }
    return EXCEPTION_EXECUTE_HANDLER;
}

static void mt_call(void *arg)
{
    call_job *j = (call_job *)arg;
    DWORD *a = j->args, f = j->fn, t = j->thisp;
    j->ok = 0;
    __try {
        if (j->pre_len) memcpy((void *)(uintptr_t)j->pre_addr, j->pre, j->pre_len);   /* запись в том же кадре главного потока */
        if (j->conv == 0) {          /* thiscall */
            switch (j->nargs) {
            case 0: j->ret = ((tc0)(uintptr_t)f)(t, 0); break;
            case 1: j->ret = ((tc1)(uintptr_t)f)(t, 0, a[0]); break;
            case 2: j->ret = ((tc2)(uintptr_t)f)(t, 0, a[0], a[1]); break;
            case 3: j->ret = ((tc3)(uintptr_t)f)(t, 0, a[0], a[1], a[2]); break;
            case 4: j->ret = ((tc4)(uintptr_t)f)(t, 0, a[0], a[1], a[2], a[3]); break;
            case 5: j->ret = ((tc5)(uintptr_t)f)(t, 0, a[0], a[1], a[2], a[3], a[4]); break;
            case 7: j->ret = ((tc7)(uintptr_t)f)(t, 0, a[0], a[1], a[2], a[3], a[4], a[5], a[6]); break;
            case 8: j->ret = ((tc8)(uintptr_t)f)(t, 0, a[0], a[1], a[2], a[3], a[4], a[5], a[6], a[7]); break;
            default: j->ret = ((tc6)(uintptr_t)f)(t, 0, a[0], a[1], a[2], a[3], a[4], a[5]); break;
            }
        } else if (j->conv == 1) {   /* stdcall */
            switch (j->nargs) {
            case 0: j->ret = ((sc0)(uintptr_t)f)(); break;
            case 1: j->ret = ((sc1)(uintptr_t)f)(a[0]); break;
            case 2: j->ret = ((sc2)(uintptr_t)f)(a[0], a[1]); break;
            case 3: j->ret = ((sc3)(uintptr_t)f)(a[0], a[1], a[2]); break;
            default: j->ret = ((sc4)(uintptr_t)f)(a[0], a[1], a[2], a[3]); break;
            }
        } else {                     /* cdecl */
            switch (j->nargs) {
            case 0: j->ret = ((cc0)(uintptr_t)f)(); break;
            case 1: j->ret = ((cc1)(uintptr_t)f)(a[0]); break;
            case 2: j->ret = ((cc2)(uintptr_t)f)(a[0], a[1]); break;
            case 3: j->ret = ((cc3)(uintptr_t)f)(a[0], a[1], a[2]); break;
            default: j->ret = ((cc4)(uintptr_t)f)(a[0], a[1], a[2], a[3]); break;
            }
        }
        j->ok = 1;
    } __except (crash_filter(GetExceptionInformation())) {
        j->ok = 0;
        logf("call 0x%08lx crashed (exception 0x%08lx) eip 0x%08lx data 0x%08lx ecx 0x%08lx stack %lx %lx %lx %lx %lx %lx %lx %lx %lx", f, GetExceptionCode(),
             g_crash[0], g_crash[1], g_crash[2], g_crash[3], g_crash[4], g_crash[5], g_crash[6], g_crash[7], g_crash[8], g_crash[9], g_crash[10], g_crash[11]);
    }
}

static void handle_call(SOCKET s, const char *q)
{
    char a[32], conv[16], args[200], body[160], pre[160];
    call_job j;
    char *p;
    memset(&j, 0, sizeof j);
    if (!query_param(q, "fn", a, sizeof a)) { reply(s, 400, "{\"error\":\"need fn\"}"); return; }
    j.fn = strtoul(a, NULL, 0);
    if (!INR(g_text, j.fn)) { reply(s, 400, "{\"error\":\"fn not in .text\"}"); return; }
    if (query_param(q, "this", a, sizeof a)) j.thisp = strtoul(a, NULL, 0);
    j.conv = 0;
    if (query_param(q, "conv", conv, sizeof conv)) j.conv = !strcmp(conv, "stdcall") ? 1 : !strcmp(conv, "cdecl") ? 2 : 0;
    if (query_param(q, "args", args, sizeof args) && args[0]) {
        for (p = strtok(args, ","); p && j.nargs < 8; p = strtok(NULL, ",")) j.args[j.nargs++] = strtoul(p, NULL, 0);
    }
    if (j.conv != 0 && j.nargs > 4) { reply(s, 400, "{\"error\":\"stdcall/cdecl: only 0..4 args\"}"); return; }   /* 0.8.2: thiscall 0..8 */
    if (query_param(q, "pre", pre, sizeof pre) && (p = strchr(pre, ':')) != NULL) {   /* pre=0xADDR:hexbytes */
        char *h = p + 1;
        *p = 0;
        j.pre_addr = strtoul(pre, NULL, 0);
        while (h[0] && h[1] && j.pre_len < sizeof j.pre) {
            char t[3] = { h[0], h[1], 0 };
            j.pre[j.pre_len++] = (BYTE)strtoul(t, NULL, 16);
            h += 2;
        }
        if (j.pre_addr < 0x10000 || j.pre_addr > g_max_app) { reply(s, 400, "{\"error\":\"bad pre addr\"}"); return; }
    }
    {   /* wait=мс (по умолчанию 15000, максимум 180000): долгие функции игры (14.12: 0x4D95C0 > 15 с) */
        DWORD wait_ms = 15000;
        if (query_param(q, "wait", a, sizeof a)) { wait_ms = strtoul(a, NULL, 0); if (wait_ms > 180000) wait_ms = 180000; }
        if (!run_on_main(mt_call, &j, wait_ms)) { reply(s, 400, "{\"error\":\"main thread timeout\"}"); return; }
    }
    logf("call 0x%08lx this=0x%08lx nargs=%lu -> ok=%lu ret=0x%08lx", j.fn, j.thisp, j.nargs, j.ok, j.ret);
    _snprintf(body, sizeof body, "{\"ok\":%s,\"ret\":\"0x%08lx\"}", j.ok ? "true" : "false", j.ret);
    reply(s, j.ok ? 200 : 400, body);
}

static void handle_alloc(SOCKET s, const char *q)
{
    char a[16], body[80];
    DWORD n = query_param(q, "size", a, sizeof a) ? strtoul(a, NULL, 0) : 256;
    void *p = VirtualAlloc(NULL, n ? n : 256, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    _snprintf(body, sizeof body, "{\"addr\":\"0x%08lx\"}", (unsigned long)(uintptr_t)p);
    reply(s, p ? 200 : 400, body);
}

/* ---------- перехват одного слота с 1 аргументом (отладка) ----------
 * /capture?vt=0x..&slot=50 — подменить слот обёрткой, сохраняющей this, arg и 128 байт по arg
 * /capture_read — последние перехваченные значения */
static DWORD g_cap_vt, g_cap_slot, g_cap_orig, g_cap_this, g_cap_arg, g_cap_count;
static BYTE g_cap_buf[128];
static DWORD __fastcall cap_wrap(DWORD thisp, DWORD edx, DWORD a1)
{
    g_cap_this = thisp; g_cap_arg = a1; g_cap_count++;
    __try { memcpy(g_cap_buf, (void *)(uintptr_t)a1, sizeof g_cap_buf); } __except (EXCEPTION_EXECUTE_HANDLER) { }
    return ((tc1)(uintptr_t)g_cap_orig)(thisp, edx, a1);
}
static void handle_capture(SOCKET s, const char *q)
{
    char a[32], b2[16];
    DWORD vt, slot, old;
    if (!query_param(q, "vt", a, sizeof a) || !query_param(q, "slot", b2, sizeof b2)) { reply(s, 400, "{\"error\":\"need vt,slot\"}"); return; }
    vt = strtoul(a, NULL, 0); slot = strtoul(b2, NULL, 0);
    if (g_cap_vt) { reply(s, 400, "{\"error\":\"capture already set\"}"); return; }
    g_cap_vt = vt; g_cap_slot = slot;
    g_cap_orig = ((DWORD *)(uintptr_t)vt)[slot];
    VirtualProtect((void *)(uintptr_t)(vt + slot * 4), 4, PAGE_READWRITE, &old);
    ((DWORD *)(uintptr_t)vt)[slot] = (DWORD)(uintptr_t)cap_wrap;
    VirtualProtect((void *)(uintptr_t)(vt + slot * 4), 4, old, &old);
    reply(s, 200, "{\"ok\":true}");
}
static void handle_capture_read(SOCKET s)
{
    sbuf b;
    int i;
    sb_init(&b);
    sb_printf(&b, "{\"count\":%lu,\"this\":\"0x%08lx\",\"arg\":\"0x%08lx\",\"orig\":\"0x%08lx\",\"hex\":\"",
              g_cap_count, g_cap_this, g_cap_arg, g_cap_orig);
    for (i = 0; i < (int)sizeof g_cap_buf; i++) sb_printf(&b, "%02x", g_cap_buf[i]);
    sb_printf(&b, "\"}");
    reply(s, 200, b.p);
    free(b.p);
}

/* ---------- аппаратная точка останова на запись (отладка: кто пишет поле) ----------
 * /watch?addr=0x..&len=4 — DR0 главного потока, только запись; /watch_read — попадания; /watch_clear.
 * На каждое попадание: EIP после записи, значение поля, до 12 адресов возврата из стека (в .text). */
#define WATCH_MAX 64
typedef struct { DWORD eip, val, stack[12], nstack; } watch_hit;
static volatile LONG g_watch_n;
static watch_hit g_watch[WATCH_MAX];
static DWORD g_watch_addr, g_watch_tid;
static PVOID g_veh;

static LONG CALLBACK watch_veh(PEXCEPTION_POINTERS e)
{
    CONTEXT *c = e->ContextRecord;
    DWORD i, *sp, n = 0;
    LONG k;
    if (e->ExceptionRecord->ExceptionCode != EXCEPTION_SINGLE_STEP || !(c->Dr6 & 1)) return EXCEPTION_CONTINUE_SEARCH;
    c->Dr6 = 0;
    k = InterlockedIncrement(&g_watch_n) - 1;
    if (k < WATCH_MAX) {
        watch_hit *h = &g_watch[k];
        h->eip = c->Eip;
        h->val = g_watch_addr ? *(DWORD *)(uintptr_t)g_watch_addr : 0;
        sp = (DWORD *)(uintptr_t)c->Esp;
        __try {
            for (i = 0; i < 512 && n < 12; i++)
                if (INR(g_text, sp[i])) h->stack[n++] = sp[i];
        } __except (EXCEPTION_EXECUTE_HANDLER) { }
        h->nstack = n;
    }
    return EXCEPTION_CONTINUE_EXECUTION;
}

static BOOL watch_set(DWORD addr, DWORD len)
{
    HANDLE t;
    CONTEXT c;
    DWORD pid, lenbits = len >= 4 ? 3 : len == 2 ? 1 : 0;
    BOOL ok;
    if (!g_veh) g_veh = AddVectoredExceptionHandler(1, watch_veh);
    g_watch_tid = GetWindowThreadProcessId(game_window(), &pid);
    t = OpenThread(THREAD_GET_CONTEXT | THREAD_SET_CONTEXT | THREAD_SUSPEND_RESUME, FALSE, g_watch_tid);
    if (!t) return FALSE;
    SuspendThread(t);
    memset(&c, 0, sizeof c);
    c.ContextFlags = CONTEXT_DEBUG_REGISTERS;
    GetThreadContext(t, &c);
    c.Dr0 = addr;
    c.Dr6 = 0;
    c.Dr7 = addr ? (1 | (1u << 16) | (lenbits << 18)) : 0;   /* L0, RW0=01 (запись), LEN0 */
    ok = SetThreadContext(t, &c);
    ResumeThread(t);
    CloseHandle(t);
    g_watch_addr = addr;
    return ok;
}

static void handle_watch(SOCKET s, const char *q, int clear)
{
    char a[32], b2[16], body[96];
    DWORD addr = 0, len = 4;
    if (!clear) {
        if (!query_param(q, "addr", a, sizeof a)) { reply(s, 400, "{\"error\":\"need addr\"}"); return; }
        addr = strtoul(a, NULL, 0) & ~3u;
        if (query_param(q, "len", b2, sizeof b2)) len = strtoul(b2, NULL, 0);
        g_watch_n = 0;
    }
    _snprintf(body, sizeof body, "{\"ok\":%s,\"addr\":\"0x%08lx\",\"tid\":%lu}",
              watch_set(addr, len) ? "true" : "false", addr, g_watch_tid);
    reply(s, 200, body);
}

static void handle_watch_read(SOCKET s)
{
    sbuf b;
    LONG i, n = g_watch_n;
    DWORD j;
    sb_init(&b);
    sb_printf(&b, "{\"count\":%ld,\"hits\":[", n);
    for (i = 0; i < n && i < WATCH_MAX; i++) {
        sb_printf(&b, "%s{\"eip\":\"0x%08lx\",\"val\":%ld,\"stack\":[", i ? "," : "", g_watch[i].eip, (long)g_watch[i].val);
        for (j = 0; j < g_watch[i].nstack; j++) sb_printf(&b, "%s\"0x%08lx\"", j ? "," : "", g_watch[i].stack[j]);
        sb_printf(&b, "]}");
    }
    sb_printf(&b, "]}");
    reply(s, 200, b.p);
    free(b.p);
}

/* ---------- перехват метода без аргументов со снимком полей объекта (отладка) ----------
 * /capture0?vt=0x..&slot=92&off=0x1300&len=0x300 — при вызове сохранить [this+off, this+off+len)
 * /capture0_read — последний снимок */
static DWORD g_c0_vt, g_c0_slot, g_c0_orig, g_c0_off, g_c0_len, g_c0_this, g_c0_count;
static BYTE g_c0_buf[0x800];
static DWORD __fastcall cap0_wrap(DWORD thisp, DWORD edx)
{
    g_c0_this = thisp; g_c0_count++;
    __try { memcpy(g_c0_buf, (void *)(uintptr_t)(thisp + g_c0_off), g_c0_len); } __except (EXCEPTION_EXECUTE_HANDLER) { }
    return ((tc0)(uintptr_t)g_c0_orig)(thisp, edx);
}
static void handle_capture0(SOCKET s, const char *q)
{
    char a[32], b2[16], c[16], d[16];
    DWORD vt, slot, old;
    if (!query_param(q, "vt", a, sizeof a) || !query_param(q, "slot", b2, sizeof b2)) { reply(s, 400, "{\"error\":\"need vt,slot\"}"); return; }
    if (g_c0_vt) { reply(s, 400, "{\"error\":\"already\"}"); return; }
    vt = strtoul(a, NULL, 0); slot = strtoul(b2, NULL, 0);
    g_c0_off = query_param(q, "off", c, sizeof c) ? strtoul(c, NULL, 0) : 0;
    g_c0_len = query_param(q, "len", d, sizeof d) ? strtoul(d, NULL, 0) : 0x100;
    if (g_c0_len > sizeof g_c0_buf) g_c0_len = sizeof g_c0_buf;
    g_c0_vt = vt; g_c0_slot = slot;
    g_c0_orig = ((DWORD *)(uintptr_t)vt)[slot];
    VirtualProtect((void *)(uintptr_t)(vt + slot * 4), 4, PAGE_READWRITE, &old);
    ((DWORD *)(uintptr_t)vt)[slot] = (DWORD)(uintptr_t)cap0_wrap;
    VirtualProtect((void *)(uintptr_t)(vt + slot * 4), 4, old, &old);
    reply(s, 200, "{\"ok\":true}");
}
static void handle_capture0_read(SOCKET s)
{
    sbuf b;
    DWORD i;
    sb_init(&b);
    sb_printf(&b, "{\"count\":%lu,\"this\":\"0x%08lx\",\"off\":\"0x%lx\",\"hex\":\"", g_c0_count, g_c0_this, g_c0_off);
    for (i = 0; i < g_c0_len; i++) sb_printf(&b, "%02x", g_c0_buf[i]);
    sb_printf(&b, "\"}");
    reply(s, 200, b.p);
    free(b.p);
}

/* ---------- трассировка vtable (только для отладки) ----------
 * /trace?vt=0x..&n=63  — подменить n слотов таблицы на заглушки-счётчики
 * /trace_read?vt=0x..  — счётчики и последний this по слотам
 * /trace_reset?vt=0x.. — обнулить счётчики
 * Заглушка на слот: mov [last+i*4], ecx ; lock inc dword [cnt+i*4] ; jmp dword [orig+i*4]
 * Регистры, кроме флагов, не трогает — безопасна для __thiscall. */
#define TRACE_MAX_TABLES 16
#define TRACE_MAX_SLOTS 128
typedef struct {
    DWORD vt; int n;
    DWORD orig[TRACE_MAX_SLOTS];
    volatile LONG cnt[TRACE_MAX_SLOTS];
    volatile DWORD last[TRACE_MAX_SLOTS];
    BYTE *stubs;
} trace_table;
static trace_table g_trace[TRACE_MAX_TABLES];

static trace_table *trace_find(DWORD vt)
{
    int i;
    for (i = 0; i < TRACE_MAX_TABLES; i++) if (g_trace[i].vt == vt) return &g_trace[i];
    return NULL;
}

static void handle_trace(SOCKET s, const char *q)
{
    char a[32], b2[16];
    DWORD vt, old;
    int n, i;
    trace_table *t;
    if (!query_param(q, "vt", a, sizeof a)) { reply(s, 400, "{\"error\":\"need vt\"}"); return; }
    vt = strtoul(a, NULL, 0);
    n = query_param(q, "n", b2, sizeof b2) ? atoi(b2) : 32;
    if (n < 1 || n > TRACE_MAX_SLOTS || !INR(g_rdata, vt)) { reply(s, 400, "{\"error\":\"bad vt/n\"}"); return; }
    if (trace_find(vt)) { reply(s, 200, "{\"ok\":true,\"already\":true}"); return; }
    for (i = 0; i < TRACE_MAX_TABLES && g_trace[i].vt; i++) ;
    if (i == TRACE_MAX_TABLES) { reply(s, 400, "{\"error\":\"too many tables\"}"); return; }
    t = &g_trace[i];
    t->stubs = (BYTE *)VirtualAlloc(NULL, n * 32, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE);
    if (!t->stubs) { reply(s, 400, "{\"error\":\"alloc\"}"); return; }
    t->n = n;
    for (i = 0; i < n; i++) {
        BYTE *p = t->stubs + i * 32;
        t->orig[i] = ((DWORD *)(uintptr_t)vt)[i];
        p[0] = 0x89; p[1] = 0x0D; *(DWORD *)(p + 2) = (DWORD)(uintptr_t)&t->last[i];          /* mov [last],ecx */
        p[6] = 0xF0; p[7] = 0xFF; p[8] = 0x05; *(DWORD *)(p + 9) = (DWORD)(uintptr_t)&t->cnt[i]; /* lock inc [cnt] */
        p[13] = 0xFF; p[14] = 0x25; *(DWORD *)(p + 15) = (DWORD)(uintptr_t)&t->orig[i];       /* jmp [orig] */
    }
    FlushInstructionCache(GetCurrentProcess(), t->stubs, n * 32);
    VirtualProtect((void *)(uintptr_t)vt, n * 4, PAGE_READWRITE, &old);
    for (i = 0; i < n; i++) ((DWORD *)(uintptr_t)vt)[i] = (DWORD)(uintptr_t)(t->stubs + i * 32);
    VirtualProtect((void *)(uintptr_t)vt, n * 4, old, &old);
    t->vt = vt;
    logf("trace on vt 0x%08lx, %d slots", vt, n);
    reply(s, 200, "{\"ok\":true}");
}

static void handle_trace_read(SOCKET s, const char *q, int reset)
{
    char a[32];
    trace_table *t;
    sbuf b;
    int i;
    if (!query_param(q, "vt", a, sizeof a) || !(t = trace_find(strtoul(a, NULL, 0)))) {
        reply(s, 400, "{\"error\":\"vt not traced\"}");
        return;
    }
    sb_init(&b);
    sb_printf(&b, "{\"vt\":\"0x%08lx\",\"slots\":[", t->vt);
    for (i = 0; i < t->n; i++) {
        sb_printf(&b, "%s[%d,\"0x%08lx\",%ld,\"0x%08lx\"]", i ? "," : "", i, t->orig[i], t->cnt[i], t->last[i]);
        if (reset) InterlockedExchange(&t->cnt[i], 0);
    }
    sb_printf(&b, "]}");
    reply(s, 200, b.p);
    free(b.p);
}

/* /census?filter=SCREEN — перепись живых объектов: класс -> число (по vftable с COL.offset == 0) */
/* 0.7.9 (30.09): раньше — хеш на 65 536 мест для ВСЕХ чисел, похожих на адрес в .rdata; когда их стало больше, поиск места не кончался и
   поток хука вис навсегда (игра жива, порт молчит). Теперь счётчик на каждый dword .rdata: искать место не нужно. */
typedef struct { int *cnt; const char *filter; } census_ctx;
static const char *primary_name(DWORD vt)
{
    DWORD col, td;
    const char *nm;
    if (vt < g_rdata.lo + 4) return NULL;
    col = ((DWORD *)(uintptr_t)vt)[-1];
    if (!INR(g_rdata, col) || col + 16 > g_rdata.hi) return NULL;
    if (((DWORD *)(uintptr_t)col)[0] != 0 || ((DWORD *)(uintptr_t)col)[1] != 0) return NULL;
    td = ((DWORD *)(uintptr_t)col)[3];
    if (!INR(g_data, td)) return NULL;
    nm = (const char *)(uintptr_t)(td + 8);
    if (nm[0] != '.' || nm[1] != '?' || nm[2] != 'A') return NULL;
    return nm;
}
static int census_cb(BYTE *lo, BYTE *hi, void *vctx)
{
    census_ctx *x = (census_ctx *)vctx;
    DWORD *p;
    for (p = (DWORD *)lo; (BYTE *)(p + 1) <= hi; p++) {
        DWORD v = *p;
        int *c;
        if (!INR(g_rdata, v) || (v & 3)) continue;
        c = &x->cnt[(v - g_rdata.lo) >> 2];
        if (*c < 0) continue;                        /* уже знаем: не нужный класс */
        if (*c == 0) {
            const char *nm = primary_name(v);
            if (!nm || (x->filter[0] && !strstr(nm, x->filter))) { *c = -1; continue; }
        }
        ++*c;
    }
    return 1;
}
static void handle_census(SOCKET s, const char *q)
{
    char raw[100], f[100];
    census_ctx x;
    sbuf b;
    DWORD i, total = (g_rdata.hi - g_rdata.lo) / 4 + 1;
    int n = 0;
    f[0] = 0;
    if (query_param(q, "filter", raw, sizeof raw)) url_decode(raw, f, sizeof f);
    x.cnt = (int *)calloc(total, sizeof(int));
    x.filter = f;
    if (!x.cnt) { reply(s, 400, "{\"error\":\"oom\"}"); return; }
    walk_regions(0, census_cb, &x);
    sb_init(&b);
    sb_printf(&b, "{\"classes\":[");
    for (i = 0; i < total; i++) {
        DWORD vt = g_rdata.lo + i * 4;
        if (x.cnt[i] <= 0) continue;
        sb_printf(&b, "%s{\"vt\":\"0x%08lx\",\"name\":", n ? "," : "", (unsigned long)vt);
        sb_json_str(&b, primary_name(vt));
        sb_printf(&b, ",\"count\":%d}", x.cnt[i]);
        n++;
    }
    sb_printf(&b, "],\"n\":%d}", n);
    free(x.cnt);
    reply(s, 200, b.p);
    free(b.p);
}

/* /classes?filter=CLUB — имена классов из RTTI, содержащие подстроку */
static void handle_classes(SOCKET s, const char *q)
{
    char f[100];
    DWORD a;
    int n = 0;
    sbuf b;
    if (!query_param(q, "filter", f, sizeof f)) f[0] = 0;
    sb_init(&b);
    sb_printf(&b, "{\"classes\":[");
    for (a = g_data.lo; a + 4 < g_data.hi && n < 2000; a++) {
        const char *p = (const char *)(uintptr_t)a;
        if (p[0] == '.' && p[1] == '?' && p[2] == 'A' && (p[3] == 'V' || p[3] == 'U') && p[-1] == 0) {
            size_t l = strnlen(p, 300);
            if (l < 300 && (!f[0] || strstr(p, f))) { if (n) sb_printf(&b, ","); sb_json_str(&b, p); n++; }
            a += (DWORD)l;
        }
    }
    sb_printf(&b, "],\"count\":%d}", n);
    reply(s, 200, b.p);
    free(b.p);
}

/* ---- Мод M3 v2 (14.12): лимит зарплаты персонала от совета ----
   CLUB_FINANCE::vfunc+0x28 = 0xBA4630 (thiscall: out, персона, роль, a5, a6; RET 0x14) — «максимальная зарплата,
   которую разрешает совет» (её зовёт окно контракта 0x591EB0 и др.). Обёртка: вызвать оригинал; если роль —
   персонал (0xB61360(роль) != 0) и this — финансы нашего клуба, вернуть max(оригинал, g_m3_min). Единицы — внутренние
   (20 ≈ $140/мес, 400 ≈ $3 000/мес). /m3?fin=0x..&min=N (min=0 — выключить). */
#define M3_VT_SLOT 0x0133577C + 0x28
#define M3_ORIG    0x00BA4630
#define M3_IS_STAFF 0x00B61360
static volatile DWORD g_m3_fin, g_m3_min, g_m3_hits;
typedef unsigned (__fastcall *m3_fn)(void *self, void *edx, void *a2, void *a3, unsigned a4, unsigned a5, int a6);
typedef char (__cdecl *m3_staff_fn)(int role);

static unsigned __fastcall m3_wrap(void *self, void *edx, void *a2, void *a3, unsigned a4, unsigned a5, int a6)
{
    unsigned r = ((m3_fn)M3_ORIG)(self, edx, a2, a3, a4, a5, a6);
    if (g_m3_min && (DWORD)(uintptr_t)self == g_m3_fin && ((m3_staff_fn)M3_IS_STAFF)((int)(a4 & 0xFF))) {
        if ((int)r < (int)g_m3_min) { r = g_m3_min; InterlockedIncrement((LONG *)&g_m3_hits); }
    }
    return r;
}

static void handle_m3(SOCKET s, const char *q)
{
    char a[32], body[200];
    DWORD old, *slot = (DWORD *)(M3_VT_SLOT);
    if (query_param(q, "fin", a, sizeof a)) g_m3_fin = strtoul(a, NULL, 0);
    if (query_param(q, "min", a, sizeof a)) g_m3_min = strtoul(a, NULL, 0);
    if (*slot != (DWORD)(uintptr_t)m3_wrap && g_m3_min) {
        if (*slot != M3_ORIG) { reply(s, 400, "{\"error\":\"unexpected vtable slot\"}"); return; }
        VirtualProtect(slot, 4, PAGE_EXECUTE_READWRITE, &old);
        *slot = (DWORD)(uintptr_t)m3_wrap;
        VirtualProtect(slot, 4, old, &old);
        logf("M3: vtable slot patched");
    }
    _snprintf(body, sizeof body, "{\"ok\":true,\"fin\":\"0x%08lx\",\"min\":%lu,\"hits\":%lu,\"patched\":%s}",
              g_m3_fin, g_m3_min, g_m3_hits, *slot == (DWORD)(uintptr_t)m3_wrap ? "true" : "false");
    reply(s, 200, body);
}

static void handle(SOCKET c)
{
    char req[4096], method[8], target[1024];
    char *path, *query;
    int n = recv(c, req, sizeof req - 1, 0);
    if (n <= 0) return;
    req[n] = 0;
    if (sscanf(req, "%7s %1023s", method, target) != 2) { reply(c, 400, "{\"error\":\"bad request\"}"); return; }
    path = target;
    query = strchr(target, '?');
    if (query) *query++ = 0;
    if (strcmp(method, "GET") != 0) { reply(c, 400, "{\"error\":\"only GET in v0.1\"}"); return; }
    if (strcmp(path, "/ping") == 0) {
        char body[512];
        _snprintf(body, sizeof body,
            "{\"ok\":true,\"fmhook\":\"" FMHOOK_VERSION "\",\"pid\":%lu,\"port\":%d,"
            "\"exe_base\":\"0x%08lx\",\"uptime_ms\":%lu}",
            GetCurrentProcessId(), g_port, (unsigned long)(uintptr_t)GetModuleHandleA(NULL),
            GetTickCount() - g_start_tick);
        reply(c, 200, body);
    } else if (strcmp(path, "/mem") == 0) {
        handle_mem(c, query);
    } else if (strcmp(path, "/rtti") == 0) {
        handle_rtti(c, query);
    } else if (strcmp(path, "/objects") == 0) {
        handle_objects(c, query);
    } else if (strcmp(path, "/scan") == 0) {
        handle_scan(c, query);
    } else if (strcmp(path, "/census") == 0) {
        handle_census(c, query);
    } else if (strcmp(path, "/watch") == 0) {
        handle_watch(c, query, 0);
    } else if (strcmp(path, "/watch_clear") == 0) {
        handle_watch(c, query, 1);
    } else if (strcmp(path, "/watch_read") == 0) {
        handle_watch_read(c);
    } else if (strcmp(path, "/capture0") == 0) {
        handle_capture0(c, query);
    } else if (strcmp(path, "/capture0_read") == 0) {
        handle_capture0_read(c);
    } else if (strcmp(path, "/capture") == 0) {
        handle_capture(c, query);
    } else if (strcmp(path, "/capture_read") == 0) {
        handle_capture_read(c);
    } else if (strcmp(path, "/call") == 0) {
        handle_call(c, query);
    } else if (strcmp(path, "/m3") == 0) {
        handle_m3(c, query);
    } else if (strcmp(path, "/alloc") == 0) {
        handle_alloc(c, query);
    } else if (strcmp(path, "/trace") == 0) {
        handle_trace(c, query);
    } else if (strcmp(path, "/trace_read") == 0) {
        handle_trace_read(c, query, 0);
    } else if (strcmp(path, "/trace_reset") == 0) {
        handle_trace_read(c, query, 1);
    } else if (strcmp(path, "/mainthread") == 0) {
        handle_mainthread(c);
    } else if (strcmp(path, "/click") == 0) {
        handle_click(c, query);
    } else if (strcmp(path, "/key") == 0) {
        handle_key(c, query);
    } else if (strcmp(path, "/shot") == 0) {
        handle_shot(c);
    } else if (strcmp(path, "/type") == 0) {
        handle_type(c, query);
    } else if (strcmp(path, "/wheel") == 0) {
        handle_wheel(c, query);
    } else if (strcmp(path, "/drag") == 0) {
        handle_drag(c, query);
    } else if (strcmp(path, "/classes") == 0) {
        handle_classes(c, query);
    } else {
        reply(c, 404, "{\"error\":\"not found\"}");
    }
}

static DWORD WINAPI server_thread(LPVOID unused)
{
    WSADATA wsa;
    SOCKET ls = INVALID_SOCKET;
    struct sockaddr_in sa;
    int port;
    (void)unused;
    if (WSAStartup(MAKEWORD(2, 2), &wsa) != 0) { logf("WSAStartup failed"); return 1; }
    for (port = PORT_FIRST; port <= PORT_LAST; port++) {
        ls = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
        if (ls == INVALID_SOCKET) break;
        memset(&sa, 0, sizeof sa);
        sa.sin_family = AF_INET;
        sa.sin_port = htons((u_short)port);
        sa.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
        {
            BOOL excl = TRUE;
            setsockopt(ls, SOL_SOCKET, SO_EXCLUSIVEADDRUSE, (const char *)&excl, sizeof excl);
        }
        if (bind(ls, (struct sockaddr *)&sa, sizeof sa) == 0 && listen(ls, 8) == 0) break;
        closesocket(ls);
        ls = INVALID_SOCKET;
    }
    if (ls == INVALID_SOCKET) { logf("no free port %d..%d", PORT_FIRST, PORT_LAST); return 1; }
    g_port = port;
    logf("HTTP on 127.0.0.1:%d", port);
    for (;;) {
        SOCKET c = accept(ls, NULL, NULL);
        if (c == INVALID_SOCKET) continue;
        handle(c);
        shutdown(c, SD_SEND);
        closesocket(c);
    }
}

/* 0.8.0 (16.12.2026): игра дважды за вечер упала в imm32+0x372C, вызванном из msctf (языки ввода Windows) при работе с окном.
   Игре IME не нужен, текст вводит /type → выключаем для всего процесса до создания первого окна. */
static void no_ime(void)
{
    HMODULE m = GetModuleHandleA("imm32.dll");
    BOOL (WINAPI *f)(DWORD);
    if (!m) m = LoadLibraryA("imm32.dll");
    if (!m) { logf("imm32 not found"); return; }
    f = (BOOL (WINAPI *)(DWORD))GetProcAddress(m, "ImmDisableIME");
    logf("ImmDisableIME(-1) -> %d", f ? (int)f((DWORD)-1) : -1);
    f = (BOOL (WINAPI *)(DWORD))GetProcAddress(m, "ImmDisableTextFrameService");
    if (f) logf("ImmDisableTextFrameService(-1) -> %d", (int)f((DWORD)-1));
}

BOOL WINAPI DllMain(HINSTANCE inst, DWORD reason, LPVOID reserved)
{
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) {
        HANDLE th;
        g_self = inst;
        g_start_tick = GetTickCount();
        DisableThreadLibraryCalls(inst);
        InitializeCriticalSection(&g_log_cs);
        log_open();
        find_sections();
        install_path_hook();
        { SYSTEM_INFO si; GetSystemInfo(&si); g_max_app = (DWORD)(uintptr_t)si.lpMaximumApplicationAddress; }
        logf("fmhook " FMHOOK_VERSION " loaded, exe base 0x%08lx", (unsigned long)(uintptr_t)GetModuleHandleA(NULL));
        no_ime();
        th = CreateThread(NULL, 0, server_thread, NULL, 0, NULL);
        if (th) CloseHandle(th);
    }
    return TRUE;
}
