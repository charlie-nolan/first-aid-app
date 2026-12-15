# PC build of the flow engine (reference for the S3 port). Needs zlib (crc32).
CFLAGS ?= -O2 -std=c99 -Wall -Wextra -Werror -fPIC
all: libs3n.so
libs3n.so: s3n_engine.c s3n_engine.h ../framework/s3n_format.h
	$(CC) $(CFLAGS) -shared -o $@ s3n_engine.c -lz -lm
clean:
	rm -f libs3n.so
