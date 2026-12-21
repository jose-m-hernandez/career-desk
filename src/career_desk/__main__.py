import sys

if sys.argv[1:2] == ["render"]:
    from .page import main

    sys.exit(main(sys.argv[2:]))

if sys.argv[1:2] == ["dump"]:
    from .dump import main

    sys.exit(main(sys.argv[2:]))

from .loader import main

sys.exit(main())
