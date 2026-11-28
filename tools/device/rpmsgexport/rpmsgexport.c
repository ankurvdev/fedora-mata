// SPDX-License-Identifier: GPL-2.0
/* rpmsgexport CTRLDEV NAME: create an rpmsg endpoint (-> /dev/rpmsgN) on an rpmsg_ctrl device */
#include <err.h>
#include <fcntl.h>
#include <linux/rpmsg.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

int main(int argc, char **argv)
{
	struct rpmsg_endpoint_info ept = { .src = 0xffffffff, .dst = 0xffffffff };
	int fd;

	if (argc != 3)
		errx(1, "usage: %s /dev/rpmsg_ctrlN NAME", argv[0]);
	if (strlen(argv[2]) >= sizeof(ept.name))
		errx(1, "name too long");
	strcpy(ept.name, argv[2]);

	fd = open(argv[1], O_RDWR);
	if (fd < 0)
		err(1, "open %s", argv[1]);
	if (ioctl(fd, RPMSG_CREATE_EPT_IOCTL, &ept) < 0)
		err(1, "create endpoint %s", ept.name);
	close(fd);
	return 0;
}
