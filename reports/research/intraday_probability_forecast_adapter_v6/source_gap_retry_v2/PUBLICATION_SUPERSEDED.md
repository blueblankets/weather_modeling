# Source-gap retry V2 publication (superseded)

The immutable V2 publication is retained as audit history, but it is not a
runnable recovery overlay. Its receipt contains 1,541 objects: the 1,522
canonical recovered cycle artifacts, four control files, and 15 superseded
retry artifacts produced before the final accepted attempts.

The V3 publication removes that ambiguity without deleting or rewriting V2.
The reviewed launch configuration and package lock bind only the V3 prefix,
where the object set is exactly the 1,522 accepted artifacts plus four control
files.
