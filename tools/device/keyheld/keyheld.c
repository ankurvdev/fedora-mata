/* keyheld <keycode>: exit 0 if any /dev/input/event* device reports the key as
 * held down right now (EVIOCGKEY), 1 otherwise. Used by the initramfs /init to
 * enter rescue mode when Volume Up (115) is held during boot. */
#include <fcntl.h>
#include <glob.h>
#include <linux/input.h>
#include <stdlib.h>
#include <sys/ioctl.h>
#include <unistd.h>

int main(int argc, char **argv)
{
	unsigned char keys[KEY_MAX / 8 + 1];
	int code = argc > 1 ? atoi(argv[1]) : KEY_VOLUMEUP;
	glob_t g;

	if (code < 0 || code > KEY_MAX || glob("/dev/input/event*", 0, NULL, &g))
		return 1;
	for (size_t i = 0; i < g.gl_pathc; i++) {
		int fd = open(g.gl_pathv[i], O_RDONLY);

		if (fd < 0)
			continue;
		if (ioctl(fd, EVIOCGKEY(sizeof(keys)), keys) >= 0 &&
		    keys[code / 8] & (1 << (code % 8)))
			return 0;
		close(fd);
	}
	return 1;
}
