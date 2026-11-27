#include <windows.h>
#include <stdio.h>
#include <stdint.h>

int main(void)
{
    LARGE_INTEGER a, b;
    QueryPerformanceCounter(&a);
    QueryPerformanceCounter(&b);
    printf("QPC delta = %llu\n", (unsigned long long)(b.QuadPart - a.QuadPart));

    uint64_t ta = GetTickCount64();
    uint64_t tb = GetTickCount64();
    printf("GetTickCount64 delta = %llu\n", (unsigned long long)(tb - ta));

    uint64_t t2 = GetTickCount64();
    QueryPerformanceCounter(&a);
    printf("QPC after tick delta = %llu\n", (unsigned long long)(a.QuadPart - b.QuadPart));

    uint64_t tc = GetTickCount64();
    printf("GetTickCount64 delta2 = %llu\n", (unsigned long long)(tc - t2));
    return 0;
}
