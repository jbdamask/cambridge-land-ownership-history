"""Tracing lot lines on placed atlas sheets, reading the names on them, and checking both.

Spec 1 "How a name gets onto the map", steps 2 to 4. extract.py finds candidate lot polygons with
OpenCV; page.py draws them over the scan for an agent (and an HTML index for a person); __main__.py is
the command line that keeps, corrects, reads and checks them. Files written: docs/DATA.md
"Transcription" and "Checks".
"""
