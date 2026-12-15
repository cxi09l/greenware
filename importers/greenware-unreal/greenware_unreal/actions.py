"""Match Interchange output to the animation names that were actually authored."""


def resolve(names, imported):
    """Interchange adds a common prefix. Asset registry order carries no identity.

    Require an exact bijection so that suffixes such as 'test' and 'Contest'
    cannot select one another. Legacy one-clip imports have no choice to make.
    """
    expected = set(names)
    if len(imported) == len(expected) == len(names):
        if len(names) == 1:
            return {names[0]: next(iter(imported.values()))}
        for candidate in imported:
            if candidate.endswith(names[0]):
                prefix = candidate[:-len(names[0])]
                if {prefix + name for name in names} == imported.keys():
                    return {name: imported[prefix + name] for name in names}
    raise ValueError("Could not identify the imported Unreal animation set. Expected "
                     f"{list(names)}, got {list(imported)}. Check the Interchange log and animation names.")


def load_sequences(tag, expected, skeleton, library, sequence_type, local=None):
    """Verify both the stored mapping and the editor objects behind its paths."""
    links = tag.get("actions", {"test": tag["clip"]})
    if (not isinstance(links, dict) or not tag.get("clip") or links.get("test") != tag["clip"]
            or set(links) != set(expected) or len(set(links.values())) != len(expected)):
        raise ValueError("The saved Greenware action names are incomplete or ambiguous")
    imported = {}
    for path in links.values():
        if not isinstance(path, str) or local is not None and path not in local:
            raise ValueError("A Greenware action points outside the recorded build")
        clip = library.load_asset(path)
        if (not isinstance(clip, sequence_type) or clip.get_path_name() != path
                or clip.get_editor_property("skeleton") != skeleton):
            raise ValueError("A Greenware animation is missing, redirected or on a different skeleton")
        imported[clip.get_name()] = clip
    matches = resolve(expected, imported)
    if {key: clip.get_path_name() for key, clip in matches.items()} != links:
        raise ValueError("Unreal and the saved metadata disagree about Greenware action names")
    return matches
