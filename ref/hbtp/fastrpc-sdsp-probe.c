// SPDX-License-Identifier: GPL-2.0
/*
 * fastrpc-sdsp-probe: step-by-step FastRPC checks against the SLPI (sdsp)
 * through the mainline driver, without libadsprpc and without dma-bufs.
 * Every argument is copied inline into the invoke buffer, which the kernel
 * takes from the memory shared with the SLPI. See notes/touch-fastrpc.md.
 *
 * Build on the phone: gcc -O2 -Wall -pthread -o fastrpc-sdsp-probe fastrpc-sdsp-probe.c
 *
 *   fastrpc-sdsp-probe open                 open and close /dev/fastrpc-sdsp
 *   fastrpc-sdsp-probe attach [sec]         INIT_ATTACH to the SLPI root PD (guest OS),
 *                                           libadsprpc's default for sdsp on this firmware
 *   fastrpc-sdsp-probe create [sec]         INIT_CREATE a user PD without a shell file
 *                                           (what HBTP's "attachuserpd" does); a listener
 *                                           refuses and logs every reverse call
 *   fastrpc-sdsp-probe module NAME [sec]    create + remotectl open(NAME) + close;
 *                                           NAME=adsp_current_process also calls getASID
 *
 * The PD on the SLPI ends with INIT_RELEASE, which the kernel sends when the
 * fd is released (at exit).
 */
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>
#include <linux/types.h>

/* include/uapi/misc/fastrpc.h */
struct fastrpc_invoke_args {
	__u64 ptr;
	__u64 length;
	__s32 fd;
	__u32 attr;
};

struct fastrpc_invoke {
	__u32 handle;
	__u32 sc;
	__u64 args;
};

struct fastrpc_init_create {
	__u32 filelen;
	__s32 filefd;
	__u32 attrs;
	__u32 siglen;
	__u64 file;
};

#define FASTRPC_IOCTL_INVOKE		_IOWR('R', 3, struct fastrpc_invoke)
#define FASTRPC_IOCTL_INIT_ATTACH	_IO('R', 4)
#define FASTRPC_IOCTL_INIT_CREATE	_IOWR('R', 5, struct fastrpc_init_create)

#define SC(method, in, out) \
	((((method) & 0x1fu) << 24) | (((in) & 0xffu) << 16) | (((out) & 0xffu) << 8))

#define REMOTECTL_HANDLE	0	/* remotectl.idl */
#define LISTENER_HANDLE		3	/* adsp_listener.idl */
#define AEE_EUNSUPPORTED	20

static int dev = -1;

static double now(void)
{
	struct timespec ts;

	clock_gettime(CLOCK_MONOTONIC, &ts);	/* close to the dmesg clock */
	return ts.tv_sec + ts.tv_nsec / 1e9;
}

#define log(fmt, ...) \
	do { printf("[%11.6f] " fmt "\n", now(), ##__VA_ARGS__); fflush(stdout); } while (0)

static void set(struct fastrpc_invoke_args *a, const void *p, size_t len)
{
	a->ptr = (uintptr_t)p;
	a->length = len;
	a->fd = -1;	/* inline: copied into the invoke buffer */
	a->attr = 0;
}

/* Returns 0, the DSP's error code, or -errno */
static int invoke(uint32_t handle, uint32_t sc, struct fastrpc_invoke_args *args)
{
	struct fastrpc_invoke inv = {
		.handle = handle,
		.sc = sc,
		.args = (uintptr_t)args,
	};
	int r = ioctl(dev, FASTRPC_IOCTL_INVOKE, &inv);

	return r == -1 ? -errno : r;
}

static void dump_strings(const uint8_t *p, size_t len)
{
	size_t i, start = 0, run = 0;

	for (i = 0; i <= len; i++) {
		if (i < len && p[i] >= 0x20 && p[i] < 0x7f) {
			if (!run++)
				start = i;
			continue;
		}
		if (run >= 4)
			printf("               \"%.*s\"\n", (int)run, p + start);
		run = 0;
	}
	fflush(stdout);
}

/* adsp_listener v2: answer every reverse call (DSP -> AP) with an error */
static void *listener(void *unused)
{
	static uint8_t bufs[256 * 1024];
	struct fastrpc_invoke_args a[4];
	uint32_t in[4], out[4], ctx = 0;
	int32_t result = -1;
	int r;

	(void)unused;
	r = invoke(LISTENER_HANDLE, SC(3, 0, 0), NULL);	/* init2 */
	log("listener init2: %d", r);
	if (r)
		return NULL;

	for (;;) {
		in[0] = ctx;		/* prevCtx */
		in[1] = result;		/* prevResult */
		in[2] = 0;		/* prevbufsLen: no output on error */
		in[3] = sizeof(bufs);	/* bufsLen */
		set(&a[0], in, sizeof(in));
		set(&a[1], NULL, 0);
		set(&a[2], out, sizeof(out));
		set(&a[3], bufs, sizeof(bufs));
		r = invoke(LISTENER_HANDLE, SC(4, 2, 2), a);	/* next2 */
		if (r) {
			log("listener next2: %d, listener stops", r);
			return NULL;
		}
		ctx = out[0];
		log("reverse call: handle %u method %u (%u in, %u out), %u input bytes -> refused",
		    out[1], (out[2] >> 24) & 0x1f, (out[2] >> 16) & 0xff,
		    (out[2] >> 8) & 0xff, out[3]);
		dump_strings(bufs, out[3] < sizeof(bufs) ? out[3] : sizeof(bufs));
		result = AEE_EUNSUPPORTED;
	}
}

static void on_alarm(int sig)
{
	(void)sig;	/* interrupts a blocked invoke (EINTR) */
}

static int open_module(const char *name)
{
	struct fastrpc_invoke_args a[4];
	uint32_t in[2], out[2] = { 0, 0 }, cin[2], cout = 0, asid = 0;
	char dlerr[256] = "";
	int r;

	in[0] = strlen(name) + 1;
	in[1] = sizeof(dlerr);
	set(&a[0], in, sizeof(in));
	set(&a[1], name, in[0]);
	set(&a[2], out, sizeof(out));
	set(&a[3], dlerr, sizeof(dlerr));
	r = invoke(REMOTECTL_HANDLE, SC(0, 2, 2), a);	/* remotectl_open */
	dlerr[sizeof(dlerr) - 1] = 0;
	log("remotectl open(%s): %d, handle 0x%x, nErr 0x%x, dlerror \"%s\"",
	    name, r, out[0], out[1], dlerr);
	if (r || out[1])
		return -1;

	if (!strcmp(name, "adsp_current_process")) {
		set(&a[0], &asid, sizeof(asid));
		r = invoke(out[0], SC(3, 0, 1), a);	/* getASID */
		log("getASID: %d, asid %u", r, asid);
	}

	cin[0] = out[0];
	cin[1] = sizeof(dlerr);
	set(&a[0], cin, sizeof(cin));
	set(&a[1], &cout, sizeof(cout));
	set(&a[2], dlerr, sizeof(dlerr));
	r = invoke(REMOTECTL_HANDLE, SC(1, 1, 2), a);	/* remotectl_close */
	log("remotectl close: %d, nErr 0x%x", r, cout);
	return 0;
}

static void usage(void)
{
	fprintf(stderr, "usage: fastrpc-sdsp-probe open | attach [sec] | create [sec] | module NAME [sec]\n");
	exit(2);
}

int main(int argc, char **argv)
{
	struct sigaction sa = { .sa_handler = on_alarm };	/* no SA_RESTART */
	const char *mode = argc > 1 ? argv[1] : "";
	const char *module = NULL;
	int secs = 10, r;
	pthread_t th;

	if (!strcmp(mode, "module")) {
		if (argc < 3)
			usage();
		module = argv[2];
		if (argc > 3)
			secs = atoi(argv[3]);
	} else if (argc > 2) {
		secs = atoi(argv[2]);
	}
	sigaction(SIGALRM, &sa, NULL);

	dev = open("/dev/fastrpc-sdsp", O_RDWR);
	if (dev < 0) {
		perror("/dev/fastrpc-sdsp");
		return 1;
	}
	log("opened /dev/fastrpc-sdsp");

	if (!strcmp(mode, "open")) {
		close(dev);
		log("closed (INIT_RELEASE sent)");
		return 0;
	} else if (!strcmp(mode, "attach")) {
		r = ioctl(dev, FASTRPC_IOCTL_INIT_ATTACH);
		log("INIT_ATTACH (root PD): %d (%s)", r, r ? strerror(errno) : "ok");
	} else if (!strcmp(mode, "create") || module) {
		struct fastrpc_init_create init = { .filelen = 0, .filefd = -1 };

		r = ioctl(dev, FASTRPC_IOCTL_INIT_CREATE, &init);
		log("INIT_CREATE (user PD, no shell file): %d (%s)", r, r ? strerror(errno) : "ok");
		if (!r && pthread_create(&th, NULL, listener, NULL))
			log("cannot start the listener thread");
	} else {
		usage();
	}

	if (!r && module) {
		alarm(secs);
		open_module(module);
		alarm(0);
	}

	if (!r) {
		log("waiting %d s; watch dmesg and /sys/class/remoteproc/*/state", secs);
		sleep(secs);
	}
	log("exiting; the kernel sends INIT_RELEASE when the fd is released");
	return 0;
}
