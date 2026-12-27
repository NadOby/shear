#include <errno.h>
#include <inttypes.h>
#include <stdio.h>
#include <string.h>

#if !defined(ARITY) || ARITY < 1 || ARITY > 3
#error "ARITY must be 1, 2 or 3"
#endif

extern int64_t control(int64_t, int64_t, int64_t);

int main(int argc, char **argv) {
    if (argc != ARITY + 1)
        return 2;

    int64_t inputs[3] = {0};
    for (int i = 0; i < ARITY; ++i) {
        const char *token = argv[i + 1];
        const char *digits = token + (token[0] == '-');
        if (*digits < '0' || *digits > '9' ||
            (*digits == '0' && strcmp(token, "0") != 0))
            return 2;

        char *end;
        errno = 0;
        intmax_t n = strtoimax(token, &end, 10);
        if (errno || *end || n < INT32_MIN || n > INT32_MAX)
            return 2;
        inputs[i] = n;
    }

    int64_t result = control(inputs[0], inputs[1], inputs[2]);
    printf("%" PRId64 "\n", result);
    return 0;
}
