#include <windows.h>
#include <stdio.h>
#include <stdint.h>

int main(void)
{
    LARGE_INTEGER a;
    uint64_t maxq = 0, maxt = 0;
    QueryPerformanceCounter(&a);
    for (uint64_t i = 0; i < 500000ULL; i++)
    {
        QueryPerformanceCounter(&a);
        if (a.QuadPart > maxq) { maxq = a.QuadPart; }
        uint64_t t = GetTickCount64();
        if (t > maxt) { maxt = t; }
    }
    printf("QPC max advance over 500k iters = %llu\n", (unsigned long long)maxq);
    printf("GetTickCount64 max advance over 500k iters = %llu\n", (unsigned long long)maxt);
    return 0;
}
