# #188 offline control comparison at f880dc9

Freeze before implementation and review independently. D3 governs graph
authority. No activation or stable interface. Leave #184 and #189 intact.
Python 3.14, Linux x86-64 LLVM 23.1.7 llvm-as, opt verification, llc and
clang link. A fixed three-slot i64 wrapper pads unused slots. C handles
checked decimal I/O only.

Admit a single function with 1–3 positional integer arguments, zero,
lt on atoms, sub on atoms and tail if up to depth two with integer leaves
(atom or subtraction). Reject everything else. Signed i32 inputs give
absolute differences at most 4294967295, exactly representable in i64.
Host checks source subset, types and bounds, authenticates full hosted
chunks against graph and registry, provides ordered records, names and
fresh identifiers, serializes tokens and records provenance. Admitted
SHEAR resolves parameters, selects instructions, signed predicates,
ordered successors, labels and returns. No host instruction templates
for computation. Inspect IR for lazy blocks and ordered operands.

Inventory every example. Run unchanged control scenarios, then after
freezing emitter add independently authored renamed true-side nesting.
Compare standalone against ordinary execution for fixed and #189 seeded
rows (both arms, negatives, permutations, equalities, reversed limits,
extrema). Reuse builds. Plant unsigned comparison per graph and reverse
subtraction where present. Require verifier-valid wrong results and clean
retry. Report counts, replay and gaps including equivalent equality ties.
Reject wrong kinds, malformed and unsupported operations and stale evidence
before use and demonstrate recovery. Start with signed abs and mutation.
Stop at comparison review or missing necessary capability.
