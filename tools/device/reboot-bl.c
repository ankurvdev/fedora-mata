/* /work/reboot-bl.c */
static long sc(long n, long a, long b, long c, long d) {
	register long x8 asm("x8") = n, x0 asm("x0") = a, x1 asm("x1") = b,
	              x2 asm("x2") = c, x3 asm("x3") = d;
	asm volatile("svc 0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2), "r"(x3) : "memory");
	return x0;
}
void _start(void) {
	sc(81, 0, 0, 0, 0);                                   /* sync */
	sc(142, 0xfee1dead, 672274793, 0xA1B2C3D4, (long)"bootloader"); /* reboot(RESTART2) */
	sc(93, 1, 0, 0, 0);                                   /* exit(1) if reboot failed */
}
