"""Filters of the cloudflare role."""


def cloudflare_has_settings(actual, wanted):
    """Tells whether a resource read from the Cloudflare API already has the wanted settings.

    The API returns more than it was given (id, timestamps, defaults): only the wanted fields
    count, at every level of nesting. Lists must have the same length and order (the order of
    ingress rules is their priority); their items are compared the same way.
    """
    if isinstance(wanted, dict):
        return isinstance(actual, dict) and all(
            key in actual and cloudflare_has_settings(actual[key], value) for key, value in wanted.items()
        )
    if isinstance(wanted, list):
        return (
            isinstance(actual, list)
            and len(actual) == len(wanted)
            and all(cloudflare_has_settings(a, w) for a, w in zip(actual, wanted))
        )
    return actual == wanted


class FilterModule:
    def filters(self):
        return {"cloudflare_has_settings": cloudflare_has_settings}
