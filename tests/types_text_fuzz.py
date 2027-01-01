"""GH-298: random code around typed values must survive printing and parsing.

    python3 -m tests.types_text_fuzz [SEED] [PROGRAMS]

Each program is the body of one function, built as graph code and not as text. It is
printed, and the text is parsed again. The test checks four things. The parsed code is
the same, apart from forms that the syntax treats as equal. A second print gives the
same text. Stored types and signatures do not change. Each printed field name is one
that the oracle in this file expects. The oracle has its own rules for what is known
about a name and shares no code with the syntax. The first problem stops the run and
shows the program, the text and the seed.
"""

import argparse
import random
import re
from collections import Counter

from shear import EntityID, State
from shear.lang import Function, function_of, load
from shear.syntax import SourceError, parse, render_program
from shear.values import Value

# A field is (name, type or None, mark). The variants and records share shape names on purpose.
VARIANTS = {
    "Ta": (("Ka", (("a1", None, ""), ("a2", "Tb", ""), ("a3", "Ra", ""))),
           ("Kb", (("b1", "Ta", ""), ("b2", "Tb", "..."))),
           ("Kc", ()),
           ("Kd", (("d1", "Rb", ""), ("d2", "Ta", "?")))),
    "Tb": (("Ka", (("x1", "Ta", ""), ("x2", "Rb", ""))),
           ("Ke", (("e1", None, ""), ("e2", None, "..."))),
           ("Kb", (("y1", "Ra", ""),)),
           ("Kd", (("z1", "Ra", "..."),)))}
RECORDS = {
    "Ra": (("r1", "Ta", ""), ("r2", "Rb", ""), ("r3", None, "")),
    "Rb": (("s1", "int", ""), ("s2", "Tb", ""), ("if", "Ra", ""), ("s4", "Ra", "...")),
    "Rc": (("l1", "Ra", "..."),),  # lists: any index reads an item
    "Rd": (("m1", "Rc", "..."),)}
# A record is one shape without a tag.
SHAPES = VARIANTS | {name: (("", fields),) for name, fields in RECORDS.items()}
# Functions to call, by the type of their result.
RESULTS = {"ga": "Ta", "gr": "Ra", "gu": "U", "gn": None}
PARAM_TYPES = ("Ta", "Tb", "Ta", "Tb", "Ra", "Rb", "Rc", "Rd", "U", "int", None)
# Few names, so that shadowing is common. Some look like types, shapes, tags or keywords.
NAMES = ("a", "b", "c", "op", "Ra", "Ka", "record", "match", "type", "x y", "ka")
LITERALS = (0, 1, 2, 3, True, False, None, "ka", "kb", "kc", "ke", "zz", (1, 2))
TAGS = ("ka", "kb", "kc", "kd", "ke", "zz")  # "zz" belongs to no type
BATCH = 8  # functions in one program text


def declarations():
    def fields(items):
        return ", ".join(name + ("?" if mark == "?" else "") + (f": {kind}" if kind else "")
                         + ("..." if mark == "..." else "") for name, kind, mark in items)

    text = "".join(f"type {name} =\n" + "".join(f"    {shape}({fields(items)})\n" for shape, items in shapes)
                   for name, shapes in VARIANTS.items())
    text += "".join(f"record {name}({fields(items)})\n" for name, items in RECORDS.items())
    return text + "type U = Ta | int\n"


# -- the generator ----------------------------------------------------------------


class Generator:
    """Graph code that often reads parts, tests tags and binds names again."""

    def __init__(self, rng, signature):
        self.rng = rng
        # Parameters declared as a variant. Only a hint for what to test: the oracle decides what is known.
        self.variants = {name: kind for name, kind in signature if kind in VARIANTS}
        self.typed = [name for name, kind in signature if kind in SHAPES]
        self.aliases = {}  # name -> subject of each ``let name = subject[0]`` in scope, even if bound again

    def maybe(self, chance):
        return self.rng.random() < chance

    def literal(self):
        return "lit", self.rng.choice(LITERALS)

    def name(self, scope):
        return ("arg", self.rng.choice(scope)) if scope else self.literal()

    def test(self, scope):
        """Mostly ``e[0] == tag`` or ``op == tag``, sometimes a near miss: ``e[1]``, ``e[True]``, tag first."""
        subject = self.name(scope)
        if self.maybe(.7):
            subject = "item", subject, ("lit", self.rng.choice([0] * 9 + [False, 1]))
        test = "eq", subject, ("lit", self.rng.choice(["ka", "kb", "kc", "kd", "ke", "ka", "kb", "zz", 1, True]))
        return ("eq", test[2], test[1]) if self.maybe(.07) else test

    def subject(self, scope):
        """A name to test, often one that was declared as a variant."""
        if self.variants and self.maybe(.6):
            return "arg", self.rng.choice(list(self.variants))
        return self.name(scope)

    def condition(self, scope, depth):
        roll = self.rng.random()
        if roll < .6 or depth <= 0:
            return self.test(scope)
        if roll < .75:  # and; a last part 0 is not False
            return ("if", self.condition(scope, depth - 1), self.condition(scope, depth - 1),
                    ("lit", self.rng.choice([False, False, False, 0])))
        if roll < .85:  # or
            return ("if", self.condition(scope, depth - 1), ("lit", self.rng.choice([True, True, 1])),
                    self.condition(scope, depth - 1))
        if roll < .93:  # not
            return "if", self.condition(scope, depth - 1), ("lit", False), ("lit", True)
        return self.expr(scope, depth - 1)

    def access(self, scope, depth):
        """A chain of reads, as ``e[1][2]`` or ``e[2:]``."""
        value = self.name(scope)
        for _ in range(self.rng.choice([1, 1, 1, 2, 3])):
            if self.maybe(.2):
                start = self.rng.randrange(5)
                end = ("len", value)  # only this end can be a rest field
                if not self.maybe(.85):
                    end = self.rng.choice([self.literal(), ("len", self.name(scope))])
                value = "slice", value, ("lit", start), end
            else:
                at = ("lit", self.rng.choice([0, 1, 1, 2, 2, 3, 4, True])) if self.maybe(.85) else self.name(scope)
                value = "item", value, at
        return value

    def expr(self, scope, depth):
        roll = self.rng.random()
        if depth <= 0 or roll < .4:
            return self.access(scope, depth) if self.maybe(.8) else self.rng.choice([self.name(scope), self.literal()])

        def child():
            return self.expr(scope, depth - 1)

        if roll < .5:
            return "tuple", *(child() for _ in range(self.rng.randrange(4)))
        if roll < .6:
            return "if", self.condition(scope, 1), child(), self.rng.choice([("lit", False), child(), child()])
        if roll < .66:
            return "call", self.rng.choice(list(RESULTS)), child()
        if roll < .7:
            return "item", ("call", self.rng.choice(list(RESULTS)), child()), ("lit", self.rng.randrange(4))
        if roll < .75:
            return self.condition(scope, 2)
        if roll < .79:
            # A parameter may hide an outer name, which then is not captured.
            params = self.rng.sample(NAMES, self.rng.randrange(3))
            if self.typed and self.maybe(.4):
                params = list(dict.fromkeys([self.rng.choice(self.typed), *params]))
            captures = [name for name in dict.fromkeys(scope) if name not in params and self.maybe(.6)]
            return "closure", tuple(params), tuple(captures), self.expr(params + captures, depth - 1)
        if roll < .83:
            return "quote", self.template(scope, depth - 1)
        if roll < .86:
            return "function", ("lit", tuple(self.rng.sample(NAMES, 2))), ("quote", self.template(scope, depth - 1))
        if roll < .88:
            return "catch", child()
        if roll < .9:
            return "catch", child(), ("k",)
        if roll < .92:
            return "apply", self.name(scope), child(), child()
        if roll < .94:
            return "applyv", child(), child()
        if roll < .96:
            return "raise", ("lit", "no_shape"), self.name(scope)
        if roll < .97:
            return "read", "cc"
        return self.rng.choice(["add", "lt", "concat", "eq", "record"]), child(), child()

    def template(self, scope, depth):
        """Code as data. Its names are its own parameters, so it must show no field."""
        roll = self.rng.random()
        if depth <= 0 or roll < .3:
            return "item", ("arg", self.rng.choice(NAMES)), ("lit", self.rng.randrange(3))
        if roll < .5:
            return "unquote", self.expr(scope, depth - 1)
        if roll < .7:  # prints like a constructor if the name is a shape's
            return "apply", ("arg", self.rng.choice(NAMES)), self.template(scope, depth - 1)
        if roll < .8:
            tag_is = "eq", ("item", ("arg", "a"), ("lit", 0)), ("lit", "ka")
            return "if", tag_is, self.template(scope, depth - 1), ("lit", False)
        return "tuple", self.template(scope, depth - 1), self.template(scope, depth - 1)

    def chain(self, scope, depth):
        """An ``if`` chain over tags of one name: the shape of a ``match``."""
        subject = self.subject(scope)
        first = "item", subject, ("lit", 0)
        if self.aliases and self.maybe(.8):  # test an alias; the oracle knows whether it still says anything
            alias = self.rng.choice(list(self.aliases))
            first, subject = ("arg", alias), ("arg", self.aliases[alias])
        tags = self.rng.sample(TAGS, self.rng.randint(1, 5))
        complete = self.maybe(.3)  # every shape of one variant, so that ``match`` may need no ``else``
        if complete:
            kind = self.variants.get(subject[1] if subject[0] == "arg" else None) or self.rng.choice(list(VARIANTS))
            tags = [shape.lower() for shape, _ in VARIANTS[kind]]
            self.rng.shuffle(tags)
        if self.maybe(.15):
            tags.append(self.rng.choice(tags))
        # Only ``raise("no_shape", subject)`` may be left out, so raise about another name too.
        raised = "raise", ("lit", "no_shape"), subject if self.maybe(.7) else self.name(scope)
        others = [self.block(scope, depth - 2), ("lit", False)]
        node = raised if self.maybe(.6 if complete else .3) else self.rng.choice(others)
        for tag in tags:
            if self.maybe(.06):
                condition = self.condition(scope, 2)
            else:
                condition = "eq", first, ("lit", tag)
            then = self.block(scope, depth - 2)
            if subject[0] == "arg" and self.maybe(.6):  # a case mostly reads the value that was tested
                then = "seq", ("item", subject, ("lit", self.rng.choice([1, 1, 2, 3]))), then
            if self.maybe(.1):
                node = "seq", node
            node = "if", condition, then, node
        return node

    def block(self, scope, depth):
        roll = self.rng.random()
        if depth <= 0:
            return self.expr(scope, 2)
        # While an alias is in scope, its subject is often bound again: the alias must then be forgotten.
        again = bool(self.aliases) and self.maybe(.4)
        if again or roll < .3:
            name, kind = self.rng.choice(NAMES), self.rng.random()
            if again:  # mostly to a copy, which often has a type
                name = self.rng.choice(list(self.aliases.values()))
                kind *= .3
            if kind < .25:  # a copy
                value = self.subject(scope)
            elif kind < .6:  # an alias of the first part
                value = "item", self.subject(scope), ("lit", 0)
            elif kind < .8:  # a part
                value = self.access(scope, 1)
            elif kind < .85:
                value = "write", "cc", self.access(scope, 1)
            else:
                value = self.expr(scope, 2)
            outer = self.aliases
            self.aliases = {alias: subject for alias, subject in outer.items() if alias != name}
            of = value[1] if value[0] == "item" and value[2] == ("lit", 0) else None
            if of and of[0] == "arg" and of[1] != name and of[1] in self.variants:
                self.aliases[name] = of[1]
            inner = scope + [name]
            # Right after that, mostly test tags, so that a stale alias would show.
            body = self.chain(inner, depth - 1) if again and self.maybe(.7) else self.block(inner, depth - 1)
            self.aliases = outer
            return "let", name, value, body
        if roll < .4:
            first = [self.statement(scope, depth - 1) for _ in range(self.rng.randrange(2))]
            return "seq", *first, self.block(scope, depth - 1)
        if roll < .85:
            return self.chain(scope, depth)
        return "if", self.condition(scope, 2), self.block(scope, depth - 1), self.block(scope, depth - 1)

    def statement(self, scope, depth):
        """A block that is not last, so it cannot bind a name."""
        node = self.block(scope, depth)
        return node if node[0] != "let" else self.expr(scope, 1)


# -- the oracle -------------------------------------------------------------------


def literal(node, kind):
    """The value of a literal of exactly that type (``True`` is not 1), or None."""
    if isinstance(node, tuple) and len(node) == 2 and node[0] == "lit" and type(node[1]) is kind:
        return node[1]
    return None


def is_boolean(node):
    """Whether ``node`` can be the right side of ``and``: else its ``if`` stays an inline ``if``."""
    if node[0] in ("eq", "lt", "arg", "read", "call", "apply", "applyv", "item"):
        return True
    if node[0] != "if":
        return False
    then, other = literal(node[2], bool), literal(node[3], bool)
    return then is False and other is True or other is False and is_boolean(node[2]) or \
        then is True and is_boolean(node[3])


class Oracle:
    """Which field names the text of one function should show.

    Every binding gets a new number, so shadowing needs no rule: ``scope`` maps a name
    to its binding, and ``facts`` maps a binding to the index of its known shape.
    """

    def __init__(self):
        self.types, self.aliases, self.expected = {}, {}, Counter()

    def binding(self, type_name, alias_of=None):
        number = len(self.types)
        self.types[number], self.aliases[number] = type_name, alias_of
        return number

    def value_type(self, node, scope, facts):
        """(type, shape index or None) of the value of ``node``, or None."""
        if node[0] == "arg":
            binding = scope.get(node[1])
            kind = self.types.get(binding)
            return None if kind is None else (kind, 0 if kind in RECORDS else facts.get(binding))
        if node[0] == "call":
            kind = RESULTS[node[1]]
        elif node[0] == "item" and (field := self.field(node, scope, facts)):
            kind = field[1]
        elif node[0] == "item":
            kind = self.item_type(node, scope, facts)
        else:
            return None
        return (kind, 0 if kind in RECORDS else None) if kind in SHAPES else None

    def item_type(self, node, scope, facts):
        """The type of ``e[i]`` if it is certainly an item of a rest field."""
        whole, index = node[1], literal(node[2], int)
        if whole[0] == "slice":  # e.rest[i]
            field = self.field(whole, scope, facts)
            return field and field[1]
        info = self.value_type(whole, scope, facts)
        if info is None or info[1] is None:
            return None
        fields = SHAPES[info[0]][info[1]][1]
        if not fields or fields[-1][2] != "...":
            return None
        before = len(fields) - 1 + (info[0] in VARIANTS)  # parts that come before the items
        return fields[-1][1] if before == 0 or index is not None and index >= before else None

    def field(self, node, scope, facts):
        """The field that ``e[i]`` or ``e[i:]`` reads, if it reads one."""
        info, at = self.value_type(node[1], scope, facts), literal(node[2], int)
        if info is None or info[1] is None or at is None:
            return None
        if info[0] in VARIANTS:
            at -= 1  # the tag
        fields = SHAPES[info[0]][info[1]][1]
        if not 0 <= at < len(fields):
            return None
        field = fields[at]
        if node[0] == "item":
            return field if field[2] != "..." else None
        # A rest field needs a name before the dot and the whole rest of it.
        whole = field[2] == "..." and node[1][0] == "arg" and node[3] == ("len", node[1])
        return field if whole else None

    def narrow(self, condition, scope, facts):
        """The facts where ``condition`` holds."""
        if condition[0] == "if":
            if literal(condition[3], bool) is False:  # and
                return self.narrow(condition[2], scope, self.narrow(condition[1], scope, facts))
            return facts
        if condition[0] != "eq":
            return facts
        tag, left, subject = literal(condition[2], str), condition[1], None
        if left[0] == "item" and left[1][0] == "arg" and literal(left[2], int) == 0:
            subject = scope.get(left[1][1])
        elif left[0] == "arg":
            subject = self.aliases.get(scope.get(left[1]))
        kind = self.types.get(subject)
        for index, (shape, _) in enumerate(VARIANTS.get(kind, ())):
            if shape.lower() == tag:
                return {**facts, subject: index}
        return facts

    def block(self, node, scope, facts):
        if node[0] == "seq":
            for part in node[1:]:
                self.block(part, scope, facts)
        elif node[0] == "let":
            _, name, value, body = node
            self.expr(value[2] if value[0] == "write" else value, scope, facts)
            info, alias_of = self.value_type(value, scope, facts), None
            if value[0] == "item" and value[1][0] == "arg" and literal(value[2], int) == 0:
                alias_of = scope.get(value[1][1])
            new = self.binding(info and info[0], alias_of)
            self.block(body, {**scope, name: new}, {**facts, new: info[1]} if info else facts)
        elif node[0] == "if":
            self.expr(node[1], scope, facts)
            self.block(node[2], scope, self.narrow(node[1], scope, facts))
            self.block(node[3], scope, facts)
        else:
            self.expr(node, scope, facts)

    def expr(self, node, scope, facts):
        op = node[0]
        if op in ("lit", "arg", "read"):
            return
        if op in ("item", "slice") and (field := self.field(node, scope, facts)):
            self.expected[field[0]] += 1
            self.expr(node[1], scope, facts)
        elif op == "slice" and node[1][0] == "arg" and node[3] == ("len", node[1]):
            self.expr(node[1], scope, facts)  # prints as e[i:], the length is not written
        elif op == "if":
            self.expr(node[1], scope, facts)
            both = literal(node[3], bool) is False and is_boolean(node[2])
            then = self.narrow(node[1], scope, facts) if both else facts
            self.expr(node[2], scope, then)
            self.expr(node[3], scope, then)
        elif op == "closure":
            self.expr(node[3], {name: scope[name] for name in node[2] if name in scope}, facts)
        elif op == "quote":
            self.template(node[1], scope, facts)
        elif op == "function":
            self.template(node[2][1], scope, facts)
        elif op == "catch":
            self.expr(node[1], scope, facts)
        else:
            for part in node[1:]:
                if isinstance(part, tuple):
                    self.expr(part, scope, facts)

    def template(self, node, scope, facts):
        """Code as data shows fields only in its holes."""
        if node[0] == "unquote":
            self.expr(node[1], scope, facts)
        elif node[0] != "lit":
            for part in node[1:]:
                if isinstance(part, tuple):
                    self.template(part, scope, facts)


# -- the checks -------------------------------------------------------------------


def normal(node):
    """``node`` without the differences that the syntax does not keep."""
    if not isinstance(node, tuple) or not node:
        return node
    if node[0] == "lit":
        if node[1] == (1, 2):  # a literal tuple reads back as a built one
            return normal(("tuple", ("lit", 1), ("lit", 2)))
        return "lit", type(node[1]).__name__, node[1]  # True is not 1
    node = tuple(normal(part) for part in node)
    if node[0] == "apply":
        return "applyv", node[1], ("tuple", *node[2:])
    if node[0] == "function" and node[1][0] == "lit":
        return "function", ("tuple", *(("lit", "str", name) for name in node[1][2])), node[2]
    if node[0] == "seq":
        parts = []
        for part in node[1:]:
            parts += part[1:] if isinstance(part, tuple) and part[:1] == ("seq",) else [part]
        return parts[0] if len(parts) == 1 else ("seq", *parts)
    return node


def program(rng, count):
    """``count`` random functions as (signature, body), and a state that holds them."""
    stub = declarations() + "cell cc: tuple = ()\n" + "".join(
        f"fn {name}(q){f' -> {result}' if result else ''}:\n    0\n" for name, result in RESULTS.items())
    functions = []
    for at in range(count):
        signature = [(name, rng.choice(PARAM_TYPES)) for name in rng.sample(NAMES, rng.randint(1, 4))]
        body = Generator(rng, signature).block([name for name, _ in signature], rng.choice([1, 2, 3, 4, 4, 5, 5]))
        functions.append((signature, body))
        params = ", ".join(f"`{name}`" + (f": {kind}" if kind else "") for name, kind in signature)
        stub += f"fn f{at}({params}):\n    (cc, ga(1), gr(1), gu(1), gn(1))\n"
    # The text gives types and signatures; the random bodies replace the stub bodies.
    state = parse(stub)
    values = dict(state.values)
    for at, (signature, body) in enumerate(functions):
        entity = EntityID(f"f{at}")
        values[entity] = Value.create(entity, Function(tuple(name for name, _ in signature), body))
    return functions, State.create(values, state.ownership)


def check(rng, count, context, counts):
    functions, state = program(rng, count)
    graph = load(state)
    text = render_program(graph)

    def report(problem, body="see the text"):
        raise AssertionError(f"{context}: {problem}\nprogram: {body!r}\ntext:\n{text}")

    try:
        parsed = parse(text)
    except SourceError as error:
        report(f"the text does not parse: {error}")
    if render_program(load(parsed)) != text:
        report("a second print differs")
    generated = {f"f{at}" for at in range(count)}
    for entity, value in state.values.items():
        if entity.value not in generated and ".links" not in entity.value and parsed.values.get(entity) != value:
            report(f"the stored value of {entity.value} changed")

    printed = {match[1]: part for part in re.split(r"\n(?=fn |#)|(?<=results)\n", text)
               if (match := re.match(r"fn (\w+)", part))}
    for at, (signature, body) in enumerate(functions):
        own = printed[f"f{at}"]
        back = function_of(parsed.values[EntityID(f"f{at}")]).body
        if normal(back) != normal(body):
            report(f"f{at} changed\nparsed:  {back!r}\nprinted:\n{own}", body)

        oracle = Oracle()
        scope = {name: oracle.binding(kind if kind in SHAPES else None) for name, kind in signature}
        oracle.block(body, scope, {})
        # One dot before a small word, outside strings, is a field. Three dots spread a list.
        shown = Counter(re.findall(r'(?<!\.)\.([a-z]+\d?)(?![\w"])', re.sub(r'"[^"]*"', '""', own)))
        extra, missing = shown - oracle.expected, oracle.expected - shown
        # ``raw(...)`` prints code without names, so only there may a name be missing.
        if extra or missing and "raw(" not in own:
            report(f"f{at} {signature}: fields not expected {dict(extra)}, missing {dict(missing)}\n"
                   f"printed:\n{own}", body)
        counts["functions"] += 1
        counts["fields"] += sum(shown.values())
        counts["match"] += len(re.findall(r"\n +match [\w` ]+:\n", own))


def main():
    arguments = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    arguments.add_argument("seed", nargs="?", type=int, default=298)
    arguments.add_argument("programs", nargs="?", type=int, default=270)
    options = arguments.parse_args()

    rng = random.Random(options.seed)
    counts = Counter()
    for start in range(0, options.programs, BATCH):
        check(rng, min(BATCH, options.programs - start),
              f"seed {options.seed}, programs from {start}", counts)
    print(f"GH-298 fuzz, seed {options.seed}: {counts['functions']} functions, "
          f"{counts['fields']} fields, {counts['match']} match blocks")
    # A generator that stops reaching fields or ``match`` must not pass.
    assert counts["functions"] == options.programs, counts
    if options.programs >= 100:  # about 5 fields and 1 match per function when all is well
        assert counts["fields"] >= 3 * options.programs and counts["match"] >= options.programs // 2, counts


if __name__ == "__main__":
    main()
