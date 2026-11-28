#include <fcntl.h>
#include <stdint.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <unistd.h>
int main(int argc, char **argv) {
	unsigned long base = strtoul(argv[1], 0, 0), len = strtoul(argv[2], 0, 0);
	int fd = open("/dev/mem", O_RDONLY | O_SYNC);
	if (fd < 0) return 1;
	volatile uint64_t *src = mmap(0, len, PROT_READ, MAP_SHARED, fd, base);
	if (src == MAP_FAILED) return 2;
	uint64_t page[512];
	for (unsigned long p = 0; p < len / 4096; p++) {
		for (int i = 0; i < 512; i++) page[i] = src[p * 512 + i];
		write(1, page, 4096);
	}
	return 0;
}
