#include <windows.h>
#include <stdio.h>
#include <stdint.h>

static uint64_t qpc(void)
{
    LARGE_INTEGER c;
    QueryPerformanceCounter(&c);
    return (uint64_t)c.QuadPart;
}

int main(void)
{
    LARGE_INTEGER f, c1, c2;
    QueryPerformanceFrequency(&f);
    printf("QPF: %llu\n", (unsigned long long)f.QuadPart);

    QueryPerformanceCounter(&c1);
    printf("QPC0: %llu\n", (unsigned long long)c1.QuadPart);

    /* busy loop: CPU actually executing */
    for (uint64_t i = 0; i < 100000000ULL; i++)
    {
    }
    QueryPerformanceCounter(&c2);
    printf("QPC busy-loop delta: %llu\n", (unsigned long long)(c2.QuadPart - c1.QuadPart));

    /* sleep 500 ms */
    Sleep(500);
    QueryPerformanceCounter(&c2);
    printf("QPC sleep(500ms) delta: %llu\n", (unsigned long long)(c2.QuadPart - c1.QuadPart));

    /* GetTickCount64 over the same span */
    uint64_t t0 = GetTickCount64();
    Sleep(500);
    uint64_t t1 = GetTickCount64();
    printf("GetTickCount64 sleep(500ms) delta: %llu\n", (unsigned long long)(t1 - t0));

    printf("QPC after sleep: %llu\n", (unsigned long long)c2.QuadPart);
    return 0;
}
