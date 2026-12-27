# Zig precedents for library descriptions and builds

**Research note · GH-196 · 2026-12-27.** The comparison uses Zig 0.15.2
and 0.16.0. The SHEAR designs below are proposals. They introduce no
syntax, module system, tool dependency, contract rule or foreign interface.

The question is whether a person or agent can discover how to use a
library, understand its obligations and judge the available evidence
without executing the provider. A build step can derive declarations.
Establishing behavior needs additional evidence.

## What Zig demonstrates

| Mechanism | Documented behavior | Question for SHEAR |
| --- | --- | --- |
| Build program | [Zig's build guide](https://ziglang.org/learn/build-system/) shows how Zig code in `build.zig` defines steps, dependencies and discoverable options. | Can admitted SHEAR functions produce a plan that a small host adapter executes? |
| C translation | [Zig 0.15.2, C Translation CLI](https://ziglang.org/documentation/0.15.2/#C-Translation-CLI) describes `@cImport` and `zig translate-c`. The latter produces inspectable Zig source. | Can a compiler frontend supply declarations as data for a SHEAR transformation? |
| Compile-time evaluation and inspection | The [0.16 language reference](https://ziglang.org/documentation/0.16.0/) describes `comptime` evaluation and `@typeInfo` for inspecting types. | Which derivations can ordinary SHEAR programs express over existing graph data? Keep evaluation budgets explicit. |
| Embedded input | [`@embedFile`](https://ziglang.org/documentation/0.16.0/#embedFile) makes file contents available at compile time. | Can a build record an immutable input snapshot separately from permission to read the live resource? |
| Target and caching | [0.16 C translation](https://ziglang.org/documentation/0.16.0/#C-Translation-CLI) shows that the target and C flags affect translated types and cache reuse. | Which changes invalidate a binding even when the header text is unchanged? |
| Allocators | [Choosing an allocator](https://ziglang.org/documentation/0.16.0/#Choosing-an-Allocator) discusses passing allocation policy to reusable code. | Who allocates, retains, transfers and releases resources on each exit path? |
| I/O | [Zig 0.16 release notes](https://ziglang.org/download/0.16.0/release-notes.html) describe explicit `Io` instances for I/O, including file and networking operations. | How can a caller identify required operations without granting authority during discovery? |

### A version distinction that matters

In Zig 0.15.2 a typical `@cImport` expression used `@cInclude` to select
headers, with macros configurable through `@cDefine` and `@cUndef`.
Zig 0.16.0 deprecated the builtin while retaining it with an Aro-based
translator in place of Clang. Its [migration example](https://ziglang.org/download/0.16.0/release-notes.html)
uses `b.addTranslateC` in the build program, exposes the result through
`createModule()`, and lets callers use an ordinary module import.
The official translation package is another customization point.
This is a precedent for separating extraction from use. It does not
choose a C frontend for SHEAR or change [D3](roadmap.md#decision-d3-hosted-execution-route).

## Proposed SHEAR path

1. **Capture inputs.** Record the artifact, included files, target ABI,
   macros, flags, reader version and any explicit annotations. A host
   service reads only authorized inputs. Retain the source locations.
2. **Derive candidates.** A tool-specific reader supplies structured facts.
   A SHEAR transformation maps those facts into proposed declarations and
   relationships. Retain unsupported constructs and conflicts as diagnostics.
3. **Describe use.** Bind public subjects to reusable constraints for inputs,
   prior state, outcomes and resulting state. Include units, permissions,
   resource lifetime, failure behavior, cleanup and valid call sequences.
   Keep general contracts separate from provider layout and calling conventions.
4. **Publish views.** Generate a human guide and a structured agent view
   from the same graph facts. Link author explanations, examples, expected
   results and recovery instructions. A prose edit alone should not change
   a contract's identity. Flag examples bound to superseded versions.
5. **Revalidate changes.** Re-extract on relevant input changes, diff the
   candidate against the current graph, preserve authored annotations and
   recheck affected dependents. Existing evidence may no longer apply.
   Keep admission and activation separate. Never load a provider or open
   a live resource merely to inspect its description.

This follows [foreign integration](../README.md#21-foreign-integration)
and the [contract model](contract_model.md), especially §§7, 13, 18–24
and 29–30. Explicit modules and imports remain [deferred](name_resolution.md#3-modules).
A first study can use a selected set of globals.

### Keep the claim, its origin and its evaluation separate

| Record | Example |
| --- | --- |
| Semantic claim | The operation accepts embedded zero bytes. |
| Origin | A provider annotation declares the claim. A header can supply the signature. A transformation may infer a candidate requirement. |
| Evidence | Record provider and adapter versions, input, context, method and scope. Distinguish tests, analysis, proofs and explicit trust assumptions. |
| Evaluation | A relevant constraint can be satisfied, violated or unknown. Missing evidence alone does not demonstrate a violation. |

Extracted, declared and inferred describe origins. A test establishes an
observation for its case. A caller's policy for accepting an unverified claim
is a separate choice. Referencing a capability cannot grant it. External
side effects need their own rules, including what survives failure.

## Worked example — two providers, one signature

Consider this illustrative header declaration with `size_t` from `<stddef.h>`.

```c
int byte_at(const unsigned char *data, size_t length, size_t index);
```

A reader can recover the names and types. For a local probe, run
`clang -x c -std=c11 -fsyntax-only -Xclang -ast-dump=json sample.h`
on a file containing the include and declaration. Record `clang -dumpmachine`
and the flags. On the observed Linux x86-64 target, Clang resolved
`size_t` to `unsigned long`. That mapping is target-specific.

[Zig's C pointer discussion](https://ziglang.org/documentation/0.16.0/#C-Pointers)
explains why a pointer declaration cannot reliably distinguish one item
from many. Here the names suggest a buffer and an extent. They do not
establish bounds, retention, ownership, failure mapping or the meaning of
an embedded zero.

For a paper comparison, model bytes as a tuple of integers in 0–255.
Require a nonnegative integer index, excluding booleans. Propose a zero-based
byte result, or a `past_end` error carrying the index. The foreign adapter
would need an explicit way to distinguish errors from valid bytes.

| Input in hex | Index | Required observation | What it distinguishes |
| --- | ---: | --- | --- |
| `41 42` | 1 | 66 | Both a length-aware and a NUL-terminated provider can pass. |
| `41 00 42` | 2 | 66 | Treating the first zero as end violates the claim. |
| `41 00 42` | 3 | `past_end(3)` | Check error mapping and attribution. |
| Same input after catching the error | 0 | 65 | Recovery still works. |

Replace the provider while retaining its signature. Old tests do not certify
the replacement. A wrapper can observe the returned byte yet still lack
evidence that the provider released the pointer. Leave non-retention unknown
unless separately established. A provider crash is a different observation
from a specified error. These are proposed traces, not executed foreign calls.

## Extending the question to resources

| Source | Facts a reader might obtain | What the caller still needs |
| --- | --- | --- |
| File schema | Fields, encoding and structural rules | Permissions, updates by other writers, atomicity and durability |
| Database catalog | Columns, nullability, keys and declared relationships at one revision | Transaction isolation, authorization, trigger effects and business rules |
| Socket API | Endpoint kinds and declared operations | Valid transitions, timeouts, cancellation, ownership and close behavior |
| TCP | [Ordered byte stream](https://www.rfc-editor.org/rfc/rfc9293.html#section-2.2) | Framing, partial reads and application acknowledgements |
| UDP | [Datagrams](https://www.rfc-editor.org/rfc/rfc768.html) | Loss, duplicates, ordering policy and retry safety |
| OpenAPI or Protocol Buffers | Declared operations or message fields | Authorization, compatibility policy, rate limits and idempotence |
| Hardware description | Register locations and bit fields | Timing, access ordering, side effects and required authority |

For example, split one framed TCP message across two reads and deliver two
frames in one read. A consumer must reconstruct frames from bytes. For UDP,
consider two identical datagrams arriving after a retry. The application
must decide whether to deduplicate them. A transport name alone cannot
supply either rule. These are analogies for SHEAR, not claims about Zig
automatically deriving protocols.

## Research order and stopping points

- [#190](https://github.com/NadOby/shear/issues/190) can test build planning
  with the [existing LLVM workload](experimental/GH-184-RESULTS.md). Compare
  clean builds, no-op rebuilds, one changed input, changed flags, failed
  steps and recovery. Reject cycles and conflicting outputs before execution.
  This needs no foreign library loader.
- [#195](https://github.com/NadOby/shear/issues/195) can test whether a person
  and an agent can predict the byte and transport traces from a description
  alone. Stop at the first missing fact or a successful prediction. Decide
  separately which descriptions are mandatory, what trust is permitted and
  how incompatible replacements affect existing dependents.
- [#194](https://github.com/NadOby/shear/issues/194) remains deferred until
  contracts and the required language foundations are implemented. The
  experimental LLVM driver establishes no general public ABI.
