# GH-208 observations

[Replay and criteria](GH-208.md) on Python 3.14. The first run prints
each distinct G1 compiler artifact read (owner, node, version, digest),
ordered frame edges and target dependencies. The second uses a fresh
session on the same live image. Host lowering supplies comparisons only
after preparation or outside the observed execution. G0 remains the seed.

Both old handle nodes enter compile_node → lower_op → upper. A bypass
of upper is impossible here because lower_op binds its result before
testing for null. The contrast is what follows.

| Node | Remaining calls in order | Total edges | Distinct compiler artifacts |
| --- | --- | ---: | ---: |
| handle/0.5 | lower_op calls child twice | 4 | 52 |
| handle/0.0 | lower_op calls seq_code, which calls child, itself, then child in the nested call | 6 | 102 |

The sequence evaluates .1, pops, then jumps to .5 and ends. Addition
evaluates .6 and .7 with an INT add check after each, adds and ends.
Decoding builds a new outer tuple. Admission retains that tuple. The
four child IDs compare equal to target keys but are distinct objects.
These are symbolic dependencies on the owning target version's code,
not embedded child chunks. No compiler frame pointer is required by these
instructions. String storage, intermediate sharing and physical copies
in native code remain unknown. Replacing upper's body binding with child's
artifact fails the existing resolver owner check before upper opens.
Restoring the table permits exact replay. This checks one substitution,
not arbitrary corruption of already verified artifacts.

The compiler stays at G1 (f8af019d). Only the target switches. The old
image (3202998f) has 228 artifacts and the new one (6251ce56) has 216.
213 new artifacts share old chunk objects. Across migrate(5) and the
next handle(1), 36 old and 20 current chunk openings yielded
(2, 7, "old tail") then 7. Both versions occur after activation, refuting
active-only retention. A separate hold survives the old tail. Its release
retires the old version, removes lookup and allows a sampled artifact
to be collected. Shared chunks remain reachable.

For LLVM-first work, preserve the admitted call binding through execution,
keep returned values usable beyond their producer frames and resolve
child IDs with the correct target version through its last user. Releasing
a version cannot destroy shared storage still in use. These observations
do not select an ABI or collector or demonstrate compiler replacement.
