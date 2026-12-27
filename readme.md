`sandwich` is a little music theory cli with an emphasis on tritone subs, functional voice leading, and recursion

`sandwich.py parse` reads melodies from midi, lilypond, musicxml, or plain text

`sandwich.py grid` builds song structures and bar counts

`sandwich.py subs` finds candidate chord substitutions

`sandwich.py key` guesses the key or mode from some notes

`sandwich.py harmonize` suggests chords and voice leadings for a melody

`sandwich.py generate` builds a song from a vamp of chords

`sandwich.py negative` reflects pitches or melodies across a key axis

`sandwich.py modulate` analyzes common tone functional voice leading between keys

see [docs/howto.md](docs/howto.md) for commands and examples

download a tar.gz from github under [releases](https://github.com/jordan-lenchitz/sandwich/releases)

read [my 2017 paper](april-2017-paper-final.pdf) if you want to learn more about the music theory :0

100% python because let's keep it weird :0

## frequently asked question

why is this called sandwich?

it does tritone subs, and a sub is a kind of sandwich. also in honor of xkcd #149:

![xkcd 149](https://imgs.xkcd.com/comics/sandwich.png)

source: [https://xkcd.com/149/](https://xkcd.com/149/)
