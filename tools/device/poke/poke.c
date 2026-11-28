/* poke <phys-addr> <value>: write one 32-bit MMIO word through /dev/mem and read it back. */
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mman.h>

int main(int argc, char **argv)
{
	if (argc < 3) {
		fprintf(stderr, "usage: poke <phys-addr> <value>\n");
		return 1;
	}
	unsigned long addr = strtoul(argv[1], NULL, 0);
	uint32_t val = strtoul(argv[2], NULL, 0);
	unsigned long base = addr & ~0xfffUL, off = addr - base;
	int fd = open("/dev/mem", O_RDWR | O_SYNC);
	if (fd < 0) { perror("/dev/mem"); return 1; }
	volatile uint32_t *p = mmap(NULL, 0x1000, PROT_READ | PROT_WRITE, MAP_SHARED, fd, base);
	if (p == MAP_FAILED) { perror("mmap"); return 1; }
	printf("%08lx: %08x -> ", addr, p[off / 4]);
	p[off / 4] = val;
	printf("%08x\n", p[off / 4]);
	return 0;
}
