# Vinyl Express Lynx S-60 protocol and serial configuration research

**Research date:** 2026-12-20  
**Target:** Vinyl Express Lynx S-60, 24-inch cutter  
**Scope:** Public documentation and source code only. No FlexiSign or other proprietary driver internals were inspected.

## Executive conclusion

Public exact-model documentation safely supports a dedicated **Vinyl Express Lynx S-60** profile with:

- command language: **HP-GL / HP-GL/2**;
- serial transport: **RS-232C**;
- default serial recommendation: **9600 baud, 8 data bits, no parity, 1 stop bit, no handshaking**;
- serial settings exposed as configurable values, because the cutter's communication parameters can be changed to match the sending software.

The strongest source is the 43-page *LYNX S-60 USER MANUAL*. It names the exact model and explicitly supplies every field in the proposed serial default. These values do not need to be inferred from a related cutter, generic HP-GL practice, or third-party software.

The evidence does **not** establish a complete exact-model byte stream. No manufacturer source or captured S-60 stream found in this research specifies:

- whether a job must begin with `IN;`;
- whether semicolon is required after every instruction accepted by this cutter;
- whether LF, CR, NUL padding, or other inter-command bytes are needed;
- whether a special end-of-job sequence is needed;
- whether transmitted coordinates use the manual's stated 0.025 mm software resolution;
- whether absolute (`PA`) or relative (`PR`) coordinates should be preferred; or
- what buffering or pacing policy is safe when handshaking is disabled.

`IN;`, semicolon-terminated commands, and ordinary HP-GL movement are reasonable implementation precedents, but they remain generic or third-party evidence—not verified Lynx S-60 requirements. A profile can therefore be created safely if its protocol envelope is conservative, configurable, and clearly marked as needing hardware validation.

## Evidence classification

This report uses the following labels:

1. **Verified exact-model** — a source explicitly identifies the Lynx S-60 and states the fact.
2. **Equivalent-family** — a first-party source explicitly maps Lynx to another GCC family, and that family's documentation states the fact. Useful corroboration, but not a substitute where exact-model evidence exists.
3. **Exact-model third-party** — public configuration or compatibility data explicitly naming the S-60, but not issued by the manufacturer or seller.
4. **Generic implementation precedent** — behavior in HP-GL documentation or software not demonstrated to be S-60-specific.
5. **User-provided configuration evidence** — a transcription or artifact supplied for this research but not independently available as a public, authoritative source. It is recorded separately and does not inherit the provenance of similar public material.
6. **Anecdotal** — user-reported experience without controlled documentation.
7. **Unresolved** — not established by the sources reviewed.

## Findings matrix

| Field | Recommended profile value | Evidence level | Basis and limitation |
|---|---|---|---|
| Device identity | Vinyl Express Lynx S-60, 24-inch cutter | **Verified exact-model** | Manual specification says `Model Name/ No. LYNX S-60 24” cutter`. |
| Command language | HP-GL and HP-GL/2 | **Verified exact-model** | Manual says `Commands HP-GL, HP-GL/2`; its troubleshooting section also requires an HP-GL/2 or HPGL command. |
| Serial interface | RS-232C | **Verified exact-model** | Manual lists `Serial (RS-232C)` alongside parallel and USB. |
| Baud | 9600 default; configurable | **Verified exact-model** | Manual explicitly recommends 9600 bps, but separately instructs the operator to match communication parameters to the software. |
| Data bits | 8 default; configurable | **Verified exact-model** | Explicit in the same recommendation; configuration text names Data Bits/Parity. |
| Parity | None default; configurable | **Verified exact-model** | Explicit in the same recommendation; configuration text names Data Bits/Parity. |
| Stop bits | 1 default | **Verified exact-model** | Explicit in the exact-model recommendation. |
| Flow control | None default | **Verified exact-model** | Manual says `none for hand shaking`. SignTools' exact-model setup page and a separately supplied screenshot transcription say hardware flow control, but neither identifies the specific control-line scheme; this lower-ranked, software-specific evidence does not override the manual. |
| Software resolution | 0.025 mm | **Verified exact-model**, narrowly | The specifications state `Software Resolution 0.025 mm`; they do not explicitly define this as one transmitted HP-GL coordinate unit. |
| Initialization | Unknown; `IN;` is a candidate | **Exact-model third-party / generic precedent** | PlotCalc's S-60 profile uses `IN;`; Inkcut's generic HP-GL protocol does too. No manufacturer requirement or captured stream was found. |
| Command terminator | Unknown; semicolon is a candidate | **Generic precedent** | Inkcut emits semicolon-terminated HP-GL. PlotCalc leaves its separate `Terminator` field empty, while its initializer itself is `IN;`. This does not prove exact-model parser rules. |
| Job prefix/suffix | None established | **Unresolved** | PlotCalc leaves `BeginWorkFile` and `EndWorkFile` empty, but that is only one third-party profile. |
| Coordinate mode | Unknown | **Conflicting/insufficient third-party evidence** | PlotCalc labels the S-60 profile `RELATIVE`; Inkcut initializes and normally emits absolute movement. Neither is manufacturer proof. |
| Coordinate scale | Unknown | **Unresolved** | Do not equate 0.025 mm software resolution with wire units without a model-specific command reference or measured output. |
| Pacing/buffering | Unknown | **Unresolved** | The manual specifies a nominal 4 MB buffer, but no exact-model public source found defines usable receive capacity, sender delays, or a safe pacing algorithm. |

## Exact-model manufacturer/manual evidence

### Manual identity and provenance

The principal artifact is a 43-page PDF titled *LYNX S-60 USER MANUAL*. The document identifies the model as `LYNX S-60`, carries an internal production date of 2004-05-26, and contains operating instructions and specifications for the cutter. A directly downloadable public copy and a browsable mirror are available:

- [PlotCalc-hosted LYNX S-60 manual PDF](https://plotcalc.com/files/Devices/manuals/2048641278/LYNX_S60_manual.pdf)
- [ManualsLib: Lynx S-60 User Manual](https://www.manualslib.com/manual/670725/Lynx-S-60.html)

The original SignWarehouse-hosted URL located during research returned HTTP 403, so the content was checked through the accessible PDF and mirror:

- `https://files.signwarehouse.com/tech_assets/manuals/Lynx_Manual.pdf`

### Command language and interfaces

The exact-model specifications state:

> `Model Name/ No. LYNX S-60 24” cutter`

> `Commands HP-GL, HP-GL/2`

> `Software Resolution 0.025 mm`

They list the interfaces as USB, parallel, and:

> `Serial (RS-232C)`

The troubleshooting material further instructs the user:

> `Be sure it is the HP-GL/2 or HPGL command.`

The manual also describes direct output from applications and, for DOS, sending an HP-GL or HP-GL/2 file with `TYPE` or `PRINT`. This supports the conclusion that the cutter accepts plot-language files directly; it does not disclose the byte-level contents of a valid file.

The direct-file and DOS `MODE` material is on PDF page 16, the HP-GL/2 warning on PDF page 35, the serial troubleshooting defaults on PDF page 36, and the specifications on PDF page 43. (A mirror's HTML page numbering can differ from the printed/PDF numbering, so this report cites PDF pages.)

### Serial defaults

The manual's communication warning says:

> `make sure your PC has the same communication protocol as the cutter – 9600 bps, no parity, 8 bits, 1 stop bit, and none for hand shaking.`

This statement independently establishes all requested default fields:

| Parameter | Exact-model recommendation |
|---|---:|
| Baud rate | 9600 bps |
| Data bits | 8 |
| Parity | None |
| Stop bits | 1 |
| Flow control/handshake | None |

The manual also says:

> `Set up the communication parameters (Baud Rate and Data Bits/ Parity) to match the setting of software package, refer to chapter 3 – “Misc” key description.`

Consequently, 9600/8/N/1/no-handshake should be shipped as the recommended default, not treated as an immutable device constant. At minimum baud, data bits, and parity are user-matchable; all serial fields should remain visible in an advanced configuration UI for recovery and compatibility.

### What “0.025 mm” does and does not prove

The manual's `Software Resolution 0.025 mm` is exact-model evidence about device resolution. Generic HP-GL literature commonly describes 0.025 mm plotter units, making a scale of 40 units/mm plausible. The manual, however, does not say “one incoming coordinate unit equals 0.025 mm,” nor provide an example command and measured movement. Therefore:

- it is safe to record **0.025 mm software resolution** as a capability;
- it is not yet safe to assert **40 transmitted units/mm** as a verified S-60 protocol fact.

That distinction matters because a driver can add scaling, switch coordinate spaces, or use HP-GL/2 setup commands before movement data.

## Identity and family-equivalence evidence

The strongest public bridge to GCC hardware is SignWarehouse's end-of-life bulletin, which explicitly lists:

> `Vinyl Express Lynx ** (GCC Bobcat)`

Source: [SignWarehouse, “Vinyl Cutters End of Life Bulletin”](https://signwarehouse.com/blogs/support/vinyl-cutters-end-of-life-bulletin)

This is first-party seller evidence that the Vinyl Express Lynx line maps to GCC Bobcat hardware. It supports using Bobcat material as family corroboration. The `**` line-level notation does not prove that every Bobcat revision, firmware behavior, connector pinout, or byte-stream detail is identical to every S-60, so family evidence remains subordinate to the exact-model manual.

A Bobcat BA-60 manual lists HP-GL/HP-GL/2 and USB, parallel, and serial interfaces, consistent with the S-60 manual:

- [ManualsLib: Signwarehouse.com Bobcat BA-60 manual](https://www.manualslib.com/manual/1442174/Signwarehouse-Com-Bobcat-Ba-60.html), specifications on [page 24](https://www.manualslib.com/manual/1442174/Signwarehouse-Com-Bobcat-Ba-60.html?page=24)

An older FCC-hosted manual is indexed as `SIGNPAL LYNX` under FCC ID `LO4LYNX S-60`. Its public mirror identifies a GCC cutting plotter, lists LYNX S-60 specifications, and requires HP-GL/HP-GL/2 commands:

- [ManualsLib: GCC Technologies SignPal Lynx user's manual](https://www.manualslib.com/manual/4547472/Gcc-Technologies-Signpal-Lynx.html)
- [FCC filing index for LO4LYNX S-60](https://fccid.io/LO4LYNXS-60)

Indexed FCC text also corroborates `9600bps, no parity, 8 bits`, but the available excerpt did not establish stop bits or flow control. The FCC PDF endpoint returned HTTP 520 during research, so no claims here depend on unseen pages. The later exact-model manual is sufficient for the complete serial recommendation.

GCC also publishes a knowledge-base item mentioning driver support for the Jaguar, Puma, Ultra, and Lynx series:

- [GCC knowledge base](https://www.gccworld.com/knowledge.php?act=view&id=16)

This confirms Lynx as a GCC-associated series, but contributes no byte-level protocol facts.

## Third-party exact-model configuration evidence

### PlotCalc device profile

PlotCalc publishes a machine-readable profile that explicitly names `LYNX S-60`:

- [PlotCalc LYNX S-60 device XML](https://plotcalc.com/files/Devices/id2048641278.xml)

The relevant fields are:

```xml
<Device>LYNX S-60</Device>
<CommandLanguage>HPGL</CommandLanguage>
<CoordinateSystem>RELATIVE</CoordinateSystem>
<MaxSheetWidth>590</MaxSheetWidth>
<Initializer>IN;</Initializer>
<BeginWorkFile></BeginWorkFile>
<EndWorkFile></EndWorkFile>
<Terminator></Terminator>
<FilePLT>OUT.PLT</FilePLT>
<MemorySize>4000000</MemorySize>
```

Its listed speeds are 30–600 mm/s and forces are 10–300 g. The 590 mm width, 600 mm/s maximum, 300 g maximum, and 4,000,000-byte nominal memory agree closely with the manual's 590 mm, 600 mm/s, 300 g, and 4 MB specifications. That agreement makes this useful exact-model configuration evidence, but PlotCalc is not the manufacturer and does not explain how its fields map to emitted bytes.

The profile directly supports these limited statements:

- PlotCalc classifies the S-60 as HPGL.
- PlotCalc configures `IN;` as its initializer.
- PlotCalc configures a relative coordinate system.
- PlotCalc does not add separate begin-work or end-work strings.

It does **not** establish that an empty `<Terminator>` means commands have no terminator. The explicit initializer already contains `;`, and the profile schema could use `Terminator` for a file-level or transport-level delimiter rather than HP-GL instruction syntax. Likewise, empty framing fields only describe this software's configuration; they are not proof that every valid S-60 job needs no prefix or suffix.

### Related GCC Bobcat profile

PlotCalc's [GCC Bobcat BI-60 XML](https://plotcalc.com/files/Devices/id605549312.xml) independently uses:

```xml
<CommandLanguage>HPGL</CommandLanguage>
<CoordinateSystem>RELATIVE</CoordinateSystem>
<Initializer>IN;</Initializer>
<BeginWorkFile></BeginWorkFile>
<EndWorkFile></EndWorkFile>
```

It also gives a 590 mm width, 4,000,000-byte memory, speeds through 600 mm/s, and forces through 300 g. Because SignWarehouse identifies Lynx as GCC Bobcat hardware, this is useful family corroboration. It is still a third-party profile—not a GCC protocol specification—and therefore cannot prove parser details, cabling, serial handshaking, or firmware equivalence.

### SignTools setup instructions and the flow-control conflict

Two public SignTools setup pages explicitly target the model:

- [SignTools 4: Lynx S-60](https://signtools4.com/Lynx_S-60.htm)
- [SignTools 4: GCC Lynx S-60](https://signtools4.com/GCC_Lynx_S-60.htm)

Search-indexed text from those pages instructs users to select an `RS 232-C` cable and configure:

> `Bits per second: 9600`

> `Data bits: 8`

> `Parity: None`

> `Stop bits: 1`

> `Flow control: Hardware`

At research time the live pages served a verification loader, so these quotations could not be checked against a stable, fully rendered page. They are therefore lower-confidence secondary evidence. The first four fields corroborate the manual. `Flow control: Hardware` conflicts with the exact-model manual's explicit `none for hand shaking` recommendation.

The conflict should not be silently blended into a single setting. The evidence-ranked implementation policy is:

1. default to **no flow control**, following the exact-model manual;
2. expose a clearly labeled **hardware-flow-control compatibility option** for a SignTools-like setup; map it to RTS/CTS only where the host API or originating software establishes that meaning, and disclose that mapping;
3. do not claim hardware flow control is the cutter's factory default; and
4. if hardware testing shows stalled or truncated long jobs with no handshaking, test RTS/CTS with a confirmed fully wired cable before changing the default.

### The DOS `MODE` example and its trailing `P`

On PDF page 16 the manual gives:

```text
MODE COM2: 9600, N, 8, 1, P
```

The first four values visibly agree with 9600 baud, no parity, 8 data bits, and 1 stop bit. This report does not assign a meaning to the final `P` without pinning the statement to the relevant DOS implementation and its authoritative `MODE` syntax. In particular, the final `P` must not be reinterpreted as parity—the parity position is already occupied by `N`—or used to overrule the manual's plain-language `none for hand shaking` instruction on PDF page 36.

## Inkcut evidence

Inkcut's public compatibility table contains all of the following relevant entries:

| Listed device | Connection | Width | Reported working |
|---|---|---:|---:|
| `vinyl express lynx s60` | Serial | 24 | Yes |
| `Vinyl Express` / `lynx` | Serial | 24 | Yes (one duplicate entry says No) |
| `Gcc` / `Bob cat 60` | Serial | 60 | Yes |
| `Gcc` / `bobcat bi-60` | Serial | 15 | Yes |

Source: [Inkcut `supported-devices.md`](https://github.com/inkcut/inkcut/blob/master/docs/supported-devices.md). Repository history places these entries in the initial public commit, [`ee57ccd3bdcfda99663766942d22a1c5ebb7d21c`](https://github.com/inkcut/inkcut/commit/ee57ccd3bdcfda99663766942d22a1c5ebb7d21c), dated 2017-12-21. This records public compatibility experience; it does not identify the tester, firmware, serial settings, cable wiring, test depth, or protocol selected for each row. The inconsistent generic Lynx duplicate further cautions against treating the table as a protocol specification.

Inkcut does not contain a dedicated Lynx S-60 protocol implementation. Its generic [HP-GL protocol](https://github.com/inkcut/inkcut/blob/master/inkcut/device/protocols/hpgl.py):

- initializes with `IN;`;
- emits `PDx,y;` and `PUx,y;` for ordinary absolute movement;
- can emit separate `PU;`/`PD;` followed by `PAx,y;`;
- emits `PRx,y;` for its relative path;
- emits `FSn;`, `VSn;`, and `SPn;`;
- optionally appends a newline to each write; and
- finishes by sending `IN;` again.

Its [protocol tests](https://github.com/inkcut/inkcut/blob/master/tests/test_protocols.py) verify representative bytes such as `IN;`, `PD3,2;`, `PU1,4;`, `PR1,2;`, `FS100;`, `VS10;`, and `SP1;`.

This is strong evidence for how a successful generic open-source HP-GL stack frames commands, and the compatibility table says users have reported the S-60 working with Inkcut. It is **not** evidence that each listed command, optional newline, final `IN;`, or Inkcut coordinate behavior was tested on an S-60. It also does not resolve the PlotCalc `RELATIVE` versus Inkcut's normal absolute-output behavior.

## Analysis of `examples/demo.plt`

The repository's [`examples/demo.plt`](../examples/demo.plt) is an ASCII HP-GL-style stream. Static analysis found:

| Property | Result |
|---|---:|
| File size | 8,204 bytes |
| Lines | 36 |
| Parsed instructions | 66 |
| Coordinate pairs | 794 |
| Commands present | `IN`, `SP`, `VS`, `FS`, `PU`, `PD` |
| Coordinate minimum | `(720, 720)` |
| Coordinate maximum | `(15280, 11280)` |
| Coordinate span | `14560 × 10560` units |

The stream starts:

```hpgl
IN;
SP1;
VS25;
FS4;
PU720,11280;PD15280,11280,15280,720,720,720,720,11280,740,11280;
```

### Compatibility assessment

The file is consistent with the evidence-preferred protocol family:

- `IN;` agrees with the exact-model PlotCalc initializer and Inkcut's generic HP-GL initializer.
- Every observed instruction uses a semicolon, agreeing with ordinary HP-GL and Inkcut's output.
- `PU`/`PD` perform movement while selecting pen-up/pen-down state, a pattern Inkcut also emits.
- `SP`, `VS`, and `FS` all appear in Inkcut's generic HP-GL implementation.
- The manual explicitly accepts HP-GL/HP-GL/2 `.PLT` files, so this file has the right high-level form.

The file is not a captured manufacturer or FlexiSign S-60 output and does not prove S-60 acceptance. In particular, the public exact-model manual does not enumerate `SP`, `VS`, or `FS` syntax or ranges. The values are, however, within the manual's broad physical maxima: `VS25` is below 600 mm/s and `FS4` is below 300 g, assuming those command arguments map directly to the physical units implied by their names.

The stream does not issue `PA` or `PR`; coordinates embedded in `PU` and `PD` are conventionally interpreted under the current HP-GL coordinate mode. Since `IN;` conventionally initializes HP-GL to absolute plotting, the file appears absolute in generic HP-GL terms. That differs from PlotCalc's `RELATIVE` profile label, but it is not necessarily a contradiction: the label may control what PlotCalc emits rather than describe the only mode accepted by the device.

### Scale inference

If—not as a verified fact—one transmitted coordinate unit is taken as the manual's 0.025 mm software resolution, then:

```text
1 / 0.025 mm = 40 units/mm
14560 / 40 = 364 mm
10560 / 40 = 264 mm
```

The drawing would therefore span approximately **364 × 264 mm**, with its minimum coordinate offset 18 mm from each zero axis. This fits within the S-60's documented 590 mm maximum cutting width. The fit is useful corroboration, but it cannot establish the scale: many alternative scales would also fit, and no measured S-60 output from this file was available.

### End-of-job behavior

The file contains no separately identified model-specific end frame. For a conservative sender, lifting the tool and deselecting the pen with `PU;SP0;` is a reasonable generic HP-GL safety footer. It is **not specified by the Lynx manual**, and PlotCalc's S-60 profile leaves `EndWorkFile` empty. A sender should therefore make the footer configurable and hardware-test whether the device expects, ignores, or reacts adversely to it. Inkcut's alternative of finishing with `IN;` is another generic precedent, not an exact-model requirement.

## Public software and configuration evidence

### PlotCalc exact-model profile

PlotCalc has a device page and downloadable configuration explicitly for `LYNX S-60`:

- [PlotCalc: software/profile information for LYNX S-60](https://plotcalc.com/en/vinyl_cutter.php?id=2048641278)

The public profile contains these relevant fields:

```xml
<Device>LYNX S-60</Device>
<CommandLanguage>HPGL</CommandLanguage>
<CoordinateSystem>RELATIVE</CoordinateSystem>
<MaxSheetWidth>590</MaxSheetWidth>
<Initializer>IN;</Initializer>
<BeginWorkFile></BeginWorkFile>
<EndWorkFile></EndWorkFile>
<Terminator></Terminator>
<FilePLT>OUT.PLT</FilePLT>
```

It also enumerates speeds from 30 through 600 mm/s and force values from 10 through 300 g. The web page reports the same 590 mm maximum width, 30–600 mm/s speed, and 10–300 g force range.

This is useful exact-model third-party configuration evidence for HP-GL and an `IN;` initializer. It is not a captured stream and does not show how PlotCalc combines its fields into final output. In particular:

- empty `BeginWorkFile` and `EndWorkFile` fields suggest that this profile adds no separate wrapper, but do not prove the cutter forbids or never needs one;
- empty `Terminator` may mean no *additional* file or command terminator, while the initializer already contains `;`;
- `RELATIVE` indicates PlotCalc's selected generation strategy, not necessarily a cutter requirement;
- `File (flash card)` in the downloaded profile means it is not direct proof of serial transport behavior.

The profile therefore supports a candidate test stream, not a normative protocol specification.

### Inkcut

Inkcut's public compatibility table includes the exact device:

> `US Cutter | vinyl express lynx s60 | Serial | 24 | Unlimited | Yes`

Source: [Inkcut supported-devices table](https://raw.githubusercontent.com/inkcut/inkcut/master/docs/supported-devices.md)

The row establishes reported serial use and successful operation, but it does not bind that row to a Lynx-specific protocol configuration. Inspection of Inkcut's source found generic HP-GL and generic serial implementations rather than an S-60-specific profile.

Inkcut's generic HP-GL protocol:

- initializes by writing `IN;`;
- emits semicolon-terminated `PU`, `PD`, `PA`, `PR`, `FS`, `VS`, and `SP` instructions;
- can append a newline as optional padding;
- normally emits absolute movement, with relative movement available;
- computes a generic scale as `1021 / INKCUT_DPI`; and
- writes `IN;` again on finish.

Source: [Inkcut `hpgl.py`](https://raw.githubusercontent.com/inkcut/inkcut/master/inkcut/device/protocols/hpgl.py)

Inkcut's generic serial configuration defaults to:

- 9600 baud;
- 8 data bits;
- parity `None`;
- 1 stop bit through pySerial's default for the enum field; and
- `xonxoff`, `rtscts`, and `dsrdtr` false through default Boolean values.

Source: [Inkcut serial transport `plugin.py`](https://raw.githubusercontent.com/inkcut/inkcut/master/inkcut/device/transports/serialport/plugin.py)

These defaults agree with the exact-model manual, which is useful corroboration. However, Inkcut's implementation details must not be mislabeled as Lynx-specific facts: its `IN;`, scaling, absolute mode, final reset, and optional newline apply through a generic HP-GL class.

### Missing or invalid public profiles

A purported CoCut `LYNX60.ECD` URL investigated during research returned a 404 HTML page, not a device definition. It supplies no evidence and should not be cited as a profile.

Targeted searches for exact-model `.PLT` samples, captured output, `IN;`, and `PR` did not locate an independent Lynx S-60 stream. Search-result absence is not proof that none exists; it means this report cannot use one to resolve framing and coordinate questions.

## User-provided configuration evidence

The user reported the following working/configured serial setup for the exact Lynx S-60:

```text
Bits per second: 9600
Data bits: 8
Parity: None
Stop bits: 1
Flow Control: Hardware
```

This is retained as **user-provided configuration evidence**, not as a public or manufacturer-authoritative source. The report establishes that this configuration was used successfully in the user's setup, but does not identify the software, software version, operating system, cutter firmware, cable wiring, or the RS-232 control lines represented by `Hardware`.

Its evidentiary limits are important:

- `9600`, 8 data bits, no parity, and one stop bit agree with the exact-model manual's recommended values.
- `Hardware` reports the software's flow-control category, but does not identify the enabled RS-232 signals. RTS/CTS is a common host-side meaning for hardware flow control, while some APIs and legacy configurations can treat DTR/DSR separately or combine modem-control behavior. Without the originating software's documentation or a control-line trace, this report does **not** translate the screenshot's `Hardware` label into a verified RTS/CTS setting.
- The hardware-flow selection conflicts with the exact-model manual's explicit recommendation of `none for hand shaking`. It is therefore a compatibility clue, not a basis for changing the profile default.

Public-source follow-up searches for the exact combination and for S-60 RTS/CTS documentation found only the already discussed SignTools-style hardware-flow guidance and anecdotal field discussion; they did not produce a manufacturer source or pin-level evidence resolving what `Hardware` denotes. A compatibility UI may preserve a generic hardware-flow choice, but an implementation must state the concrete mapping its serial API uses and should test it with a correctly wired cable.

## Anecdotal field report

A Signs101 discussion reports an early S-60 working at 9600 baud, 8 data bits, no parity, 1 stop bit, with **hardware** flow control:

- [Signs101: “Flexi with Lynx S-60 serial to USB”](https://signs101.com/threads/flexi-with-lynx-s-60-serial-to-usb.10010)

This is relevant as a troubleshooting clue, especially where a USB-to-serial adapter or cable wiring affects modem-control lines. It conflicts with the exact-model manual's recommended “none for hand shaking,” has no controlled trace, and may reflect local adapter, cable, software, or firmware conditions. It must not replace the no-flow-control default. A UI may nevertheless offer hardware flow control as an advanced fallback; if its serial API implements that choice as RTS/CTS, it should say so rather than implying that every source using the word `Hardware` has established RTS/CTS.

## Protocol details that remain unresolved

### Initialization

`IN;` is supported by two public implementation precedents: the exact-model PlotCalc profile and Inkcut's generic HP-GL implementation. It is also a standard-looking HP-GL initialization instruction. No reviewed Lynx/GCC manufacturer text says that the S-60 requires it, what state it resets, or whether sending it at job completion is desirable.

**Implementation treatment:** make `IN;` a profile-level candidate initializer, preferably configurable or disableable. Do not describe it as manufacturer-verified.

### Instruction and line termination

Generic HP-GL syntax and Inkcut use semicolons. That supports generating conventional instructions such as `PU;` and `PA100,100;`. It does not establish whether the S-60 accepts omitted final semicolons, requires CR/LF, tolerates whitespace, or needs pacing bytes. PlotCalc's empty `Terminator` field is ambiguous because semicolons can be embedded in command templates.

**Implementation treatment:** semicolon-terminate generated HP-GL instructions as a conservative interoperability choice; avoid appending CR/LF or NUL unless hardware tests show a need. Keep optional line padding separate from command termination.

### End-of-job framing

No exact-model source defines an EOF marker or shutdown sequence. PlotCalc has empty begin/end fields; Inkcut sends `IN;` on finish, but that is generic behavior. DOS `TYPE`/`PRINT` support suggests ordinary file completion can delimit a job, but does not prove how serial firmware identifies completion or when it starts cutting buffered data.

**Implementation treatment:** initially use transport EOF/idle after the final complete HP-GL instruction, without inventing a model-specific suffix. Treat optional finish-reset behavior as experimental; a reset might alter origin or buffered state.

### Coordinate mode and units

PlotCalc selects relative coordinates while Inkcut generally emits absolute coordinates. The exact manual identifies HP-GL/HP-GL/2 but prescribes neither. Both may be accepted language features, yet support and behavior should be verified on hardware, especially for negative coordinates and origin handling.

The manual's 0.025 mm software resolution is compatible with 40 units/mm, but no exact-model command example connects the two. Inkcut's generic scale is also not device proof.

**Implementation treatment:** expose coordinate scaling as a named profile value and validate it with a non-cutting pen test or a small low-force square. Record measured dimensions before promoting 40 units/mm to verified status. Use one coordinate mode consistently per test.

### Flow control and pacing

The manual explicitly recommends no handshaking and lists a nominal `Buffer Size 4 MB`; its troubleshooting section also recognizes both an empty and a full buffer. Those facts do not establish how much of the nominal memory is available to incoming serial data, when the cutter consumes it, or how a sender should pace a stream. No source found specifies sender delays or a safe pacing algorithm.

**Implementation treatment:** default XON/XOFF, RTS/CTS, and DSR/DTR flow control off. Use bounded writes and wait for operating-system writes to drain; avoid assuming that OS drain means the cutter has executed or internally consumed all bytes. If large jobs fail, investigate chunking/pacing and cable pinout before silently switching the default to hardware flow control.

## Recommended dedicated profile

The evidence safely supports the following profile metadata and defaults:

```text
profile_name: Vinyl Express Lynx S-60
language: HP-GL / HP-GL/2
transport: serial RS-232C
baud_rate: 9600
data_bits: 8
parity: none
stop_bits: 1
xon_xoff: false
rts_cts: false
dsr_dtr: false
serial_fields_user_configurable: true
```

Candidate protocol settings, which must carry lower confidence in code/comments and tests:

```text
initializer: "IN;"              # third-party exact-model + generic precedent
instruction_terminator: ";"     # conventional HP-GL precedent
line_padding: none              # no exact-model requirement found
job_prefix: none                # unresolved
job_suffix: none                # unresolved
coordinate_mode: unverified     # test PA and/or PR deliberately
units_per_mm: unverified        # 40 is plausible, not yet exact-model proof
```

The profile should not silently claim that `HP-GL / HP-GL/2` means every command in either language is implemented. Start with a minimal subset needed for cutting and validate each emitted instruction.

## Hardware-validation plan

The remaining uncertainties can be resolved without proprietary-driver analysis:

1. **Cable and safe setup:** identify and verify the RS-232C cable wiring independently; the reviewed manual tells the user to connect an RS-232C cable but does not provide a connector pinout or state whether straight-through or null-modem wiring is required. Install a pen or use minimum force so failed scaling cannot damage media or the strip.
2. **Serial baseline:** set both ends to 9600/8/N/1 with all software and hardware flow control disabled.
3. **Minimal initialization test:** compare a tiny conventional HP-GL job with and without `IN;`, changing one variable only.
4. **Terminator test:** use semicolon-complete instructions first. Test CR/LF only if the baseline fails; do not conflate newline padding with semicolon command termination.
5. **Scale measurement:** draw a nominal 10 mm or 20 mm square using an explicitly recorded candidate scale; measure actual travel and calculate the device's observed units/mm.
6. **Coordinate mode:** test a small positive-coordinate `PA` job and an equivalent `PR` job from a known origin. Record direction, origin, and post-job head position.
7. **Media-size polling:** send `OH;` with the pen/blade raised and compare the response and any reported limits with the loaded media. PlexiSign treats the response as `Xlow,Ylow,Xhigh,Yhigh` in 0.025 mm plotter units and leaves the current size untouched if the cutter does not reply or the reply cannot be parsed. Until verified on the exact unit, check any polled width/height before cutting.
8. **Job ending:** observe whether the final movement runs after the last semicolon and idle/close. Separately test any reset suffix because `IN;` may change state.
9. **Buffer stress:** only after tiny jobs pass, increase stream size while logging chunk sizes and timing. If failure occurs, test conservative pacing before enabling RTS/CTS.
10. **Capture evidence:** retain the exact bytes sent, serial settings, cable/adapter identity, firmware identification if available, dimensions, and outcome. A successful controlled capture can upgrade candidate values to locally verified behavior.

A useful first test should contain only initialization (if enabled), pen-up positioning, a very small square, pen-up, and no speculative device-control escape sequences.

## Safety verdict

### Safe to implement now

- A named Lynx S-60 profile rather than an undifferentiated generic cutter.
- HP-GL/HP-GL/2 as the supported language family.
- RS-232C as a supported transport.
- Configurable defaults of **9600/8/N/1/no flow control**.
- Exact-model capability metadata such as 24-inch class, 590 mm maximum width where useful, and 0.025 mm software resolution, provided resolution is not mislabeled as confirmed wire scaling.

### Safe only as provisional, testable behavior

- `IN;` initialization.
- Semicolon after each generated command.
- No separate job prefix or suffix.
- A specific `PA` or `PR` generation strategy.
- A 40-units/mm coordinate scale.
- HP-GL `OH;` media-size polling interpreted as hard-clip limits in plotter units.

### Not supported by current evidence

- Claiming a mandatory exact-model byte envelope.
- Claiming CR/LF, NUL padding, or a special EOF sequence is required.
- Claiming hardware flow control is the factory default.
- Claiming the S-60 is protocol-identical in every detail to every GCC Bobcat.
- Claiming full HP-GL/2 command coverage.

## Source register

### Exact-model and first-party/family material

1. *LYNX S-60 USER MANUAL*, 43 pages: [direct PDF](https://plotcalc.com/files/Devices/manuals/2048641278/LYNX_S60_manual.pdf); [ManualsLib mirror](https://www.manualslib.com/manual/670725/Lynx-S-60.html).
2. SignWarehouse, [“Vinyl Cutters End of Life Bulletin”](https://signwarehouse.com/blogs/support/vinyl-cutters-end-of-life-bulletin), explicit `Vinyl Express Lynx ** (GCC Bobcat)` mapping.
3. GCC Technologies, [SignPal Lynx user's manual mirror](https://www.manualslib.com/manual/4547472/Gcc-Technologies-Signpal-Lynx.html), also indexed under FCC ID `LO4LYNX S-60` at [FCC ID index](https://fccid.io/LO4LYNXS-60).
4. SignWarehouse/GCC Bobcat BA-60, [manual mirror](https://www.manualslib.com/manual/1442174/Signwarehouse-Com-Bobcat-Ba-60.html), [specifications page](https://www.manualslib.com/manual/1442174/Signwarehouse-Com-Bobcat-Ba-60.html?page=24).
5. GCC, [knowledge-base item mentioning Lynx-series driver support](https://www.gccworld.com/knowledge.php?act=view&id=16).

### Public implementations and reports

6. PlotCalc, [LYNX S-60 device page and profile](https://plotcalc.com/en/vinyl_cutter.php?id=2048641278).
7. Inkcut, [supported devices](https://raw.githubusercontent.com/inkcut/inkcut/master/docs/supported-devices.md), [generic HP-GL implementation](https://raw.githubusercontent.com/inkcut/inkcut/master/inkcut/device/protocols/hpgl.py), and [generic serial transport](https://raw.githubusercontent.com/inkcut/inkcut/master/inkcut/device/transports/serialport/plugin.py).
8. Signs101, [“Flexi with Lynx S-60 serial to USB”](https://signs101.com/threads/flexi-with-lynx-s-60-serial-to-usb.10010), anecdotal and conflicting flow-control report.

## Bottom line

The public record is strong enough for a dedicated Lynx S-60 identity, language selection, RS-232C transport, and **configurable 9600/8/N/1/no-handshake defaults**. It is not strong enough to label initialization, separators, end framing, coordinate mode, or coordinate scale as verified device requirements. Implement those as conservative HP-GL candidates, keep them isolated and testable, and upgrade their confidence only after a controlled S-60 byte-stream or hardware test supplies the missing evidence.
