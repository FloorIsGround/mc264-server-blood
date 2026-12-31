# Sign text

Place a standing, wall, hanging or wall hanging sign to open its front
editor. Use an existing sign from the side you want to edit. Holding a
block and crouching lets you place against the sign. To select an oak
sign, use `/give oak_sign` or `/give oak_hanging_sign`.

Each side has four lines of plain black text. A line can use up to 240
UTF-8 bytes. The graphical editor may impose a tighter visual width.
Control characters, line separators and section-sign formatting codes
are rejected. Text resembling JSON or commands remains literal. Colors,
glowing ink, waxing and click actions are unsupported.

## Editing and delivery

[signs.blood](../server/signs.blood) grants one editor per connection and
reserves both sides of that sign. A grant is valid for one submission
within 1,200 active ticks. The server verifies the target position, selected
face, current sign state, loaded view, interaction range and teleport
sequence. A block replacement invalidates the grant. Reopening a sign
uses the player's position relative to its board, including the mounting
offset of ordinary wall signs.

For protocol 779, both editor packets use ID 62. The clientbound packet
carries the block position and slot. The serverbound reply carries the
position, four UTF-8 lines and then the slot. Front is 1 and back is 0.
The client receives a block entity update before the editor opens.
Accepted edits go to all players viewing that chunk. The server sends
the current text again after a returning player's chunk batch.

Updates use clientbound ID 7 with block entity type 7 for ordinary signs
and type 8 for hanging signs. The NBT for each side contains a list of
four literal strings encoded in modified UTF-8, including UTF-16 surrogate
pairs for supplementary characters.

## Persistence

The sign shares the [chunk save](storage.md) with its supporting block
state. A sign record begins with format version 1 and its one-byte block
entity type, followed by eight VarInt-length-prefixed UTF-8 strings in
front then back order. Its maximum size is 1,938 bytes. Clearing both
sides removes the record. The editor reservation is transient. The
read-only Anvil preview does not import existing block entity contents.

## Checks

Run `scripts/workshop-blood test signs_tests.blood` for side selection, text limits,
lease validation and observer delivery. The TCP check places and breaks
blocks. Use an empty, disposable server on a test port.

```sh
python3 -B tests/signs.py 127.0.0.1 25575 --trace build/signs.txt
tests/compat/check.sh build/signs.txt
```

The TCP check uses two players, verifies both faces and compressed text,
leaves the sign's chunk until the server evicts it, and returns to verify
the saved text. Packet checks do not establish how the editor renders in
a graphical client.
