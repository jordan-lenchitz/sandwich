# sandwich howto

run any command from the repo folder with python (windows) or python3 (macos / linux). no pip install needed for the cli. every subcommand also takes --json if you want machine-readable output.

## parse

reads melodies from plain text, lilypond, musicxml (.xml, .musicxml, .mxl), or midi (optional mido install) and outputs a normalized note table. supports rests (r, rq, r8), barlines (|), and dotted rhythms.

    python3 sandwich.py parse "c4q d4e e4e | f4q. g4e"
    python3 sandwich.py parse "\relative c' { \key d \major \time 4/4 d4 e fis g | <a cis e>2 d2 }" --format lilypond

## subs

finds tritone substitution candidates ranked by 3rd-to-7th guide-tone swap, tritone preservation, resolution pull toward an optional --target root, and common tones. also prints the related ii-V tritone-sub pair for dominant chords.

    python3 sandwich.py subs "g b d f" --target c
    python3 sandwich.py subs "c e g bb" --top 5
    python3 sandwich.py subs --root ab --quality maj7 --all-qualities

## modulate

analyzes modulation paths and common-tone functional voice-leading between two keys (tonic / predominant / dominant shifts, neo-riemannian PLR word, circle-of-fifths delta, pivot chords, V7, bII7, and enharmonic vii°7 pivots).

    python3 sandwich.py modulate "C major" "g# minor" --all-24
    python3 sandwich.py modulate "bb minor" "G major" --harmonic-minor
    python3 sandwich.py modulate "g minor" "E major" --picardy --harmonic-minor

## cycle

analyzes a sequence of keys and tracks shared-pitch functional paths across groups (for example, groups of 4 in Kapustin Op. 82 where a single common pitch traces ^3 -> ^6 -> ^7 -> ^3 = T -> P -> D -> T).

    python3 sandwich.py cycle --preset kapustin
    python3 sandwich.py cycle --preset shostakovich
    python3 sandwich.py cycle --keys "C major, g# minor, F major, c# minor" --group-size 4

## harmonize

builds a global functional harmonization for a melody using dynamic programming, harmonic rhythm (--rhythm auto, beat, half, bar, note), secondary dominants, modal mixture, and optional voicings (--voicing closed, drop2, drop3, smooth).

    python3 sandwich.py harmonize "c4q d4e e4e f4q g4q a4q b4q c5h" --voicing smooth
    python3 sandwich.py harmonize "a4 b4 c5 d5 e5 f5 g#5 a5" --sevenths --voicing drop2

## negative

reflects pitches or melodies across the tonic-dominant (minor/major third) axis of a key.

    python3 sandwich.py negative "c4 e4 g4 b4" --key "C major"
    python3 sandwich.py negative "g4 b4 d5 f5" --key C

## grid

builds a recursive song structure grid with bar counts and timestamps, preserving identical shapes across repeated top-level section letters while balancing proportions across sections.

    python3 sandwich.py grid --length-sec 240 --tempo 80 --meter 4/4 --top ABACABA --sub "A=aaba,B=aabc,C=aabc"

## generate

builds a multi-section progression from a vamp of chords separated by | using compatible harmonic transformation rules (tritone subs, relative key, kapustin PLP/PRP shift, modal mixture, secondary dominants, backdoor subs, coltrane changes, and more).

    python3 sandwich.py generate "ab c eb g | ab c d f | ab c eb g | ab c db f" --form ABACA --voicing drop2 --rhythm bossa --seed 7

## key

guesses likely keys and modes from a list of pitches using Krumhansl-Schmuckler tonal correlation, scale fit, and leading-tone resolution.

    python3 sandwich.py key "a b c d e f g# a"
    python3 sandwich.py key "c d e f g a b"
