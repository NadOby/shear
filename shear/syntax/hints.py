"""What to write instead, for what other languages have and SHEAR has not (docs/syntax.md section 9)."""

from __future__ import annotations


_LOOP = "SHEAR has no loops. A function calls itself with the next values"
_OPERATOR = "SHEAR has no division. Write a function that subtracts and counts"
_IMPORT = "SHEAR has no import. Name all files of the program on the command line"
_DEFINE = "a function is 'fn NAME(PARAMETERS):'. It stands on its own line, outside other functions"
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
    "lambda": "a function as a value is 'fn(PARAMETERS): EXPRESSION', or 'closure' if it uses names around it",
    "match": "match takes one name, which needs a type with shapes. Give a value a name with 'let' first",
    "assert": "a condition on parameters is a 'requires' in a with block. An error is raise(\"KIND\", VALUE)",
    "pass": "a function always has a result. Write 'none' if there is nothing to say",
    "try": "an error is caught with catch(EXPRESSION), which gives [\"ok\", RESULT] or [\"failed\", ERROR]",
    "var": "a name for a value is 'let NAME = VALUE'",
    "const": "a name for a value is 'let NAME = VALUE'",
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
    "%": _OPERATOR,
    "&": "write 'and'",
    "!": "write 'not'",
    "'": _TEXT,
    ";": "each statement has its own line",
}

_LIST = "the type of a list is 'tuple'. Items with one type need a record: 'record NAME(items: TYPE...)'"
_NO_TYPE = "leave the type out if the value can be anything"

TYPES = {
    **dict.fromkeys(("list", "List", "array", "Array", "Tuple", "Sequence"), _LIST),
    **dict.fromkeys(("string", "String", "text"), "the type of a text is 'str'"),
    **dict.fromkeys(("integer", "Int", "Integer", "number"), "the type of a number is 'int'"),
    **dict.fromkeys(("float", "double"), "SHEAR has only whole numbers, with the type 'int'"),
    **dict.fromkeys(("uint", "UInt", "nat"), "a number from 0 on is 'int in 0..'"),
    **dict.fromkeys(("boolean", "Bool", "Boolean"), "the type is 'bool'"),
    **dict.fromkeys(("any", "Any", "object"), _NO_TYPE),
    **dict.fromkeys(("None", "null", "void"), "the type is 'none'"),
}
UNDECLARED = "a program declares its own types, with 'record NAME(FIELDS)' or 'type NAME ='"
ITEMS = _LIST
