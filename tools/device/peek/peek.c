/* peek <phys-addr> <count>: read <count> 32-bit MMIO words from /dev/mem with
 * single volatile loads (no memcpy, so no wide or unaligned device accesses). */
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <unistd.h>

int main(int argc, char **argv)
{
	if (argc < 3) {
		fprintf(stderr, "usage: peek <phys-addr> <count>\n");
		return 1;
	}
	unsigned long addr = strtoul(argv[1], NULL, 0);
	unsigned long n = strtoul(argv[2], NULL, 0);
	unsigned long base = addr & ~0xfffUL, off = addr - base;
	size_t len = (off + 4 * n + 0xfff) & ~0xfffUL;
	int fd = open("/dev/mem", O_RDONLY | O_SYNC);
	if (fd < 0) { perror("/dev/mem"); return 1; }
	volatile uint32_t *p = mmap(NULL, len, PROT_READ, MAP_SHARED, fd, base);
	if (p == MAP_FAILED) { perror("mmap"); return 1; }
	for (unsigned long i = 0; i < n; i++)
		printf("%08lx: %08x\n", addr + 4 * i, p[off / 4 + i]);
	return 0;
}
