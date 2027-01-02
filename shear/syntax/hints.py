"""What to write instead, for what other languages have and SHEAR has not (docs/syntax.md section 9)."""

from __future__ import annotations


_LOOP = ("SHEAR has no loops. Write a second function below this one, not inside it, that calls itself with the next values. "
         "To add up a list: 'fn add_all(items, i, result):' with the line "
         "'add_all(items, i + 1, result + items[i]) if i < len(items) else result', and call add_all(items, 0, 0)")
_OPERATOR = ("SHEAR has no division. For a from 0 and b from 1 on, write 'fn divided(a, b):' with the line "
             "'0 if a < b else 1 + divided(a - b, b)'")
_MUTABLE = "a name for a value is 'let NAME = VALUE'. It never changes"
_LENGTH = "the length is len(VALUE)"
_APPEND = "a list never changes. A new one with an item more is [...LIST, ITEM]"
_RECORD = "'record NAME(FIELDS)' gives names to the parts of a list, and 'type NAME =' has several shapes"
_RAISE = "an error is raise(\"KIND\", VALUE)"
_IMPORT = "SHEAR has no import. Name all files of the program on the command line"
_DEFINE = "a function is 'fn NAME(PARAMETERS):'. It stands on its own line, outside other functions"
_CLOSURE = "'closure(PARAMETERS) captures(NAMES): EXPRESSION', where NAMES are those that it uses from around it"
_TEXT = "a text is written in double quotes"

NAMES = {
    "return": "SHEAR has no return. The last line of a block is its result",
    "for": _LOOP,
    "while": _LOOP,
    "break": _LOOP,
    "continue": _LOOP,
    "print": "SHEAR has no print. The result of the function is printed",
    "import": _IMPORT,
    "from": _IMPORT,
    "def": _DEFINE,
    "func": _DEFINE,
    "function": _DEFINE,
    "lambda": f"a function as a value is {_CLOSURE}",
    "match": "match stands at the start of a line, and not after '='. It takes one name: 'match NAME:'",
    "assert": "a condition on parameters is a 'requires' in a with block. An error is raise(\"KIND\", VALUE)",
    "pass": "a function always has a result. Write 'none' if there is nothing to say",
    "try": "an error is caught with catch(EXPRESSION), which gives [\"ok\", RESULT] or [\"failed\", ERROR]",
    "var": _MUTABLE,
    "const": _MUTABLE,
    "throw": _RAISE,
    "append": _APPEND,
    "push": _APPEND,
    "length": _LENGTH,
    "sum": "write a function that goes through the list and carries the sum in a parameter",
    "abs": "write 'a if 0 <= a else 0 - a'",
    "class": _RECORD,
    "struct": _RECORD,
    "str": "SHEAR cannot turn a value into a text",
    "max": "write 'a if a > b else b'",
    "min": "write 'a if a < b else b'",
    "range": _LOOP,
    "True": "write 'true'",
    "False": "write 'false'",
    "None": "write 'none'",
    "null": "write 'none'",
    "nil": "write 'none'",
}

CHARACTERS = {
    "/": _OPERATOR,
    "%": ("SHEAR has no '%'. For a from 0 and b from 1 on, write 'fn remainder(a, b):' with the line "
          "'a if a < b else remainder(a - b, b)'"),
    "&": "write 'and'",
    "!": "write 'not'",
    "'": _TEXT,
    ";": "each statement has its own line",
}

# The word at the start of a line outside functions.
OUTSIDE = dict.fromkeys(("let", "var", "const"), "outside functions, a fixed value is a function: 'fn NAME(): VALUE', "
                        "with VALUE on its own line")

SIGNS = {"brace": "{", "equals": "=", "paren": "(", "dots": "..", "colon": ":"}
INSIDE = ("a function cannot be inside another one. Move it below this function, to the left edge without spaces before "
          "'fn NAME(PARAMETERS):', and give it all that it uses as parameters")
IF = "an if inside a line is 'A if CONDITION else B', without 'then'"
JOIN = "'+' is for numbers. Write [x, y, ...REST] instead of [x, y] + REST"
LAST = ("a block ends with its result, and a name is gone when its block ends. Write the value without 'let NAME ='. "
        "To choose a value, write 'let NAME = A if CONDITION else B'")
BLOCK = "a block starts after ':' on the next line, 4 spaces further right, without '{' and '}'"

CALL = "to call a value, give it a name first: 'let f = VALUE', and then f(ARGUMENTS)"
ACTIVATED = f"'fn(PARAMETERS): EXPRESSION' is code for activate. A function to call is {_CLOSURE}"
PARAMETERS = f"a function has one list of parameters. It can return another function: {_CLOSURE}"

OPERATORS = {
    "|": "write 'or'",
    "=": "'=' changes a cell only. A list with another item is a new one: [...LIST[:i], ITEM, ...LIST[i + 1:]]",
}

CASES = {
    "case": "a case is only the name of a shape: 'NAME:'",
    "_": "'else:' is the case for all other shapes",
    "default": "'else:' is the case for all other shapes",
}

METHOD = "SHEAR has no methods. A function takes the value: f(VALUE)"
METHODS = {
    **dict.fromkeys(("append", "push", "add"), _APPEND),
    **dict.fromkeys(("length", "len", "size"), _LENGTH),
}

_LIST = "the type of a list is 'tuple'. Items with one type need a record: 'record NAME(items: TYPE...)'"
_NO_TYPE = "leave the type out if the value can be anything"

TYPES = {
    **dict.fromkeys(("list", "List", "array", "Array", "Tuple", "Sequence"), _LIST),
    **dict.fromkeys(("string", "String", "text"), "the type of a text is 'str'"),
    **dict.fromkeys(("integer", "Int", "Integer", "number"), "the type of a number is 'int'"),
    **dict.fromkeys(("float", "double"), "SHEAR has only whole numbers, with the type 'int'"),
    **dict.fromkeys(("uint", "UInt", "nat", "Nat"), "a number from 0 on is 'int in 0..'"),
    **dict.fromkeys(("i8", "i16", "i32", "i64", "u8", "u16", "u32", "u64", "usize", "isize", "long"),
                    "the type of every number is 'int'. With limits it is a range, as in 'int in 0..255'"),
    **dict.fromkeys(("dict", "Dict", "map", "Map", "HashMap", "object", "Object"),
                    "SHEAR has lists only. A list of pairs can be 'record Pair(key, value)' and 'record Pairs(all: Pair...)'"),
    **dict.fromkeys(("Option", "Optional", "Maybe"), "a value that may be missing is 'TYPE | none'"),
    **dict.fromkeys(("boolean", "Bool", "Boolean"), "the type is 'bool'"),
    **dict.fromkeys(("any", "Any"), _NO_TYPE),
    **dict.fromkeys(("None", "null", "void"), "the type is 'none'"),
}
UNDECLARED = "a program declares its own types, with 'record NAME(FIELDS)' or 'type NAME ='"
ITEMS = _LIST
