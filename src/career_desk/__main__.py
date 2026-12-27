import sys

USAGE = """usage: python3 -m career_desk [--help]
       python3 -m career_desk render --out OUT [--select ID]
       python3 -m career_desk dump [--help]

Reads the export folder named by DESK_EXPORT_DIR, contract version 1 or 2 (the
manifest says which; README.md lists the fields). It never writes to that folder.

  (no command)  one line per feed; in version 2 also one "fault:" line each for
                rows that match no application and counts that do not add up.
                Exits 0, or 2 when a feed is refused.
  render        write OUT/index.html (python3 -m career_desk render --help)
  dump          print the computed view model as JSON; in version 2 an id the
                applications index does not have is not printed
"""

# Only an argument list that is exactly a request for help: anything else goes on as before.
if sys.argv[1:] in (["--help"], ["-h"], ["dump", "--help"], ["dump", "-h"]):
    print(USAGE, end="")
    sys.exit(0)

if sys.argv[1:2] == ["render"]:
    from .page import main

    sys.exit(main(sys.argv[2:]))

if sys.argv[1:2] == ["dump"]:
    from .dump import main

    sys.exit(main(sys.argv[2:]))

from .loader import main

sys.exit(main())
