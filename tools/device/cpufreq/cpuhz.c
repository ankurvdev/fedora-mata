/* Estimate the CPU clock: a chain of dependent ADDs retires one per cycle. */
#include <stdio.h>
#include <time.h>
#define ADD8 "add %0, %0, #1\n\tadd %0, %0, #1\n\tadd %0, %0, #1\n\tadd %0, %0, #1\n\tadd %0, %0, #1\n\tadd %0, %0, #1\n\tadd %0, %0, #1\n\tadd %0, %0, #1\n\t"
int main(void)
{
	unsigned long x = 0, n = 20000000;     /* 20M iterations x 64 adds */
	struct timespec a, b;
	clock_gettime(CLOCK_MONOTONIC, &a);
	for (unsigned long i = 0; i < n; i++)
		__asm__ volatile(ADD8 ADD8 ADD8 ADD8 ADD8 ADD8 ADD8 ADD8 : "+r"(x));
	clock_gettime(CLOCK_MONOTONIC, &b);
	double s = (b.tv_sec - a.tv_sec) + (b.tv_nsec - a.tv_nsec) / 1e9;
	printf("%.0f MHz (%.2f s)\n", n * 64.0 / s / 1e6, s);
	return x == 0;
}
