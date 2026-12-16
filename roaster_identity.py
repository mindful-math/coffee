"""Keep dated catalogues and saved views attached to renamed roasters."""


def name_aliases(roasters):
    canonical = {row['name'] for row in roasters}
    aliases = {}
    for row in roasters:
        for old in row.get('previous_names', []):
            if old == row['name']:
                continue
            if old in canonical or (old in aliases and aliases[old] != row['name']):
                raise ValueError(f'Ambiguous previous roaster name: {old}')
            aliases[old] = row['name']
    return aliases


def rename_inventory(frame, aliases):
    if frame.empty or not aliases or 'Roaster' not in frame:
        return frame
    return frame.assign(**{'Roaster':frame['Roaster'].replace(aliases)})


def rename_statuses(statuses, aliases):
    return [dict(row, roaster=aliases.get(row['roaster'], row['roaster'])) for row in statuses]


def website_host(url):
    from urllib.parse import urlsplit
    return (urlsplit(url).hostname or '').casefold().removeprefix('www.').rstrip('.')


def website_domains(roaster):
    return {website_host(url) for url in [roaster['url'], *roaster.get('previous_urls', [])]}


def registered_hosts(roasters):
    hosts = {}
    for roaster in roasters:
        for host in website_domains(roaster):
            if host in hosts and hosts[host]['name'] != roaster['name']:
                raise ValueError(f'Ambiguous roaster website: {host}')
            hosts[host] = roaster
    return hosts
