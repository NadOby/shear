#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

typedef struct { bool boolean; int64_t number; } Value;
extern int64_t entry(int64_t boolean, int64_t number);

_Noreturn void wrong_kind(void) {
    fputs("LanguageError language/wrong_kind expected int: entry: lt operands must be int\n", stderr);
    exit(1);
}
#include <errno.h>
#include <inttypes.h>
#include <string.h>

int main(int argc, char **argv) {
    if (argc != 2)
        return 2;

    const char *token = argv[1];
    Value input;
    if (strcmp(token, "true") == 0 || strcmp(token, "false") == 0) {
        input = (Value){true, token[0] == 't'};
    } else {
        const char *digits = token + (token[0] == '-');
        if (*digits < '0' || *digits > '9' ||
            (*digits == '0' && strcmp(token, "0") != 0))
            return 2;

        char *end;
        errno = 0;
        intmax_t n = strtoimax(token, &end, 10);
        if (errno || *end || n < INT32_MIN || n > INT32_MAX)
            return 2;
        input = (Value){false, n};
    }

    int64_t result = entry(input.boolean, input.number);
    printf("%" PRId64 "\n", result);
    return 0;
}
