/* GH-238 fixed argument and bounded result transport. */
#include <errno.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

extern int replay(unsigned char *, __int128, __int128);

static int read_i64(const char *text, int64_t *value) {
    char *end;
    errno = 0;
    intmax_t n = strtoimax(text, &end, 10);
    if (errno || end == text || *end || n < INT64_MIN || n > INT64_MAX) return 0;
    *value = n;
    return 1;
}

int main(int argc, char **argv) {
    int64_t capacity, first, second = 0;
    if ((argc != 3 && argc != 4) || !read_i64(argv[1], &capacity) ||
        capacity < 0 || capacity > 128 || !read_i64(argv[2], &first) ||
        (argc == 4 && !read_i64(argv[3], &second))) return 10;

    unsigned char scratch[130], result[130];
    memset(scratch, 0xA5, sizeof scratch);
    memset(result, 0xA5, sizeof result);
    int report = replay(scratch + 1, first, second);
    unsigned size = (unsigned)report & 255;
    unsigned branch = (unsigned)report >> 8;
    if (size > 128 || branch > 1 || scratch[0] != 0xA5 ||
        scratch[129] != 0xA5) return 11;

    if (size > (unsigned)capacity) {
        for (size_t i = 0; i < sizeof result; ++i)
            if (result[i] != 0xA5) return 11;
        return printf("%u %" PRId64 " guards-intact\n", size, capacity) > 0 ? 12 : 13;
    }
    memcpy(result + 1, scratch + 1, size);
    if (result[0] != 0xA5 || result[capacity + 1] != 0xA5) return 11;
    if (putchar((int)branch) == EOF || fwrite(result + 1, 1, size, stdout) != size ||
        fflush(stdout) == EOF) return 13;
    return 0;
}
