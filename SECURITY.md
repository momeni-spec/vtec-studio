# Security

VTEC Studio runs locally. It reads the data folder you choose, writes only to the results folder, and uses the
internet only for: the Kp index and quiet days (GFZ), IGS satellite metadata, the place name of a station
(OpenStreetMap) and the NGL station list. Certificates are always verified.

If you find a security problem (for example a way to make the program write outside the results folder, or to run
code from a data file), please do **not** open a public issue. Write to **momeny8902@gmail.com** with a description
and, if possible, a minimal example. You will receive an answer as soon as possible, and the fix will be credited to
you if you wish.

Only the latest release is maintained.
