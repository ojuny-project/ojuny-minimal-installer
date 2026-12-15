# Screen flow

The installer runs on the console started by `systemd.services.ojuny-minimal-install`.
It is one full-screen TUI built from focusable controls: text fields, selection
lists, checkboxes, read-only rows and a button bar. No mouse, no graphical
toolkit.

## Controls

| Key | Action |
| --- | --- |
| `up`, `down`, `tab`, `shift-tab` | move focus between the controls and the button bar |
| `left`, `right` | move between the buttons when the button bar has focus |
| `enter` | edit a text field, open a selection list, toggle a checkbox, or press the focused button |
| `space` | toggle a checkbox or press the focused button |
| `esc` | cancel a text edit or close a selection list |
| typing | filter a selection list with more than 12 entries |
| `q`, `ctrl-c` | quit to a root shell |

Every form screen ends with `Back`, `Continue` and `Quit`. Continue validates
the screen; the first invalid field shows its error and receives focus. There
are no letter navigation keys.

A text field edits in place: the value stays on its row. The focused row is
marked with `>`; while the field is being edited the marker becomes `*`, the
value is drawn bold and reversed, the hardware cursor sits in the field, and
the footer reads `typing edits`. `enter` accepts, `esc` cancels, `ctrl-u`
clears, `home`, `end` and the arrows move the caret, `backspace` and `delete`
remove characters.

A selection list opens on `enter`. Arrows move the selection, `enter` selects,
`esc` cancels. A list with more than 12 entries shows a filter line; typing
narrows it and `backspace` removes a filter character.

A checkbox toggles with `enter` or `space`. A field that does not apply to the
current choice is hidden and skipped by navigation.

## Screens

1. Welcome. Machine model, firmware, memory, CPU count, network state and the
   number of eligible disks. Missing commands or less than 3.5 GiB of RAM stop
   the installer. No network loops on retry.
2. Template. `Repository URL`, `Access token` and `Branch`. An empty URL
   installs the embedded `ojuny-minimal-template`; a URL clones that
   repository. The token only applies to an HTTP(S) URL and is stored as
   `~/.git-credentials` with mode `0600`. When a URL is set and `Branch` is
   empty, the installer fetches the remote branch names and shows them with
   `other`. Selecting a name fills `Branch`; `other` returns to the form so a
   name can be typed. A failed or empty fetch leaves the field as free text
   and uses the repository default.
3. Git origin. Optional origin URL and token for the installed configuration.
   Empty means no remote.
4. System. Locale, console keymap, timezone, hostname, username, full name,
   password and password confirmation. The timezone is chosen from the zone
   list and filtered by typing. The installed account uses bash; the shell is
   not selectable.
5. Disk. Firmware, target disk, disk mode (`erase` or `free`), free space,
   filesystem, home drive, swap, LUKS2 root, passphrase, serial console, final
   action. The free-space row shows the largest region that fits the 30 GiB
   minimum.
   - `Home drive`: `none`, `reformat` or `existing`.
   - `Home disk`: whole disks for `reformat`, excluding the target disk, the
     live medium, removable and USB disks, and mounted devices.
   - `Home partition`: supported unmounted partitions for `existing`,
     excluding the target disk, the ESP and the live medium. LUKS partitions are
     labelled `LUKS`.
   - `Home filesystem`: `ext4`, `btrfs`, `xfs` or `f2fs` for `reformat`.
   - `Encrypt home`: optional LUKS2 for `reformat`; off by default.
   - `Home key`: shown for encrypted `reformat` with encrypted root and states
     that the home partition uses the root passphrase.
   - `Home passphrase`: shown for encrypted `reformat` with plain root or a
     selected existing LUKS partition. For existing LUKS with encrypted root it
     is optional; empty uses the root passphrase, and a different passphrase
     adds the root passphrase as an extra key. Plain existing partitions do not
     ask for it.
   The device rows appear only for the mode that uses them.
6. Summary. Read-only recap of every value that reaches the engine, including
   the home mode, the selected home device and whether home encryption is used.
   Encrypted-root homes show whether they use the root passphrase or added the
   root key. The passphrase is never displayed. Continue asks for the final
   confirmation (`install`, `go back`, `quit`).
7. Progress. Current phase, completed phases, a rolling log tail and a store
   path counter. The install cannot be cancelled here.
8. Failure. The error, the log path and an offer to start a root shell. The
   target stays mounted for inspection.
9. Finished. The configuration path and the install log location, then reboot
   or power off.

Validation runs when a screen advances and only reports problems that belong
to that screen, so an error is shown next to the value that caused it. The
template branch is checked with `git check-ref-format --branch`; an empty
branch is valid and means the repository default.

## Template sources

The embedded template and a repository URL are both sources of modules. The
installer always writes the account, hostname, configuration, hardware,
bootloader and imports modules from the System and Disk screens, commits the
result and installs it. A template URL does not bring a prepared account or
host registration of its own.
