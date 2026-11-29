# Updating Nebula

`sudo nebula update` proposes the newest version of the major your server runs, and skips the versions between: their
migrations are played during the update. A new major version is proposed once your server runs the newest version of
its own major. It asks for an action of yours, or changes the system: before asking you to type its number,
`sudo nebula update` shows the section of that major below, from the archive it verified.

Each major version adds its section, `## <major>`, saying what to do before or after the update. The release of a
major version is refused without it.
