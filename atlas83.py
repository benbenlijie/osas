"""OSAS 8.3: atlas83.py"""

import ast


def imports(files, paths):
    edges = set()
    invalid = []
    for source in sorted(set(paths)):
        if source not in files or not source.endswith('.py'):
            continue
        try:
            tree = ast.parse(files[source])
        except SyntaxError:
            invalid.append(source)
            continue

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                modules = [node.module]
            else:
                continue
            for module in modules:
                target = module.split('.', 1)[0] + '.py'
                if target in files and target != source:
                    edges.add((source, target))

    return {'edges': [list(edge) for edge in sorted(edges)], 'invalid': invalid}


def links(runs, decisions):
    resolved = set(decisions)
    history = []
    result = {}
    for run in runs:
        issues = set(run['issues'])
        paths = set(run['paths'])
        related = []
        for previous_id, previous_issues, previous_paths in history:
            common_issues = issues & previous_issues
            common_paths = paths & previous_paths
            if common_issues or common_paths:
                related.append({
                    'id': previous_id,
                    'issues': sorted(common_issues),
                    'paths': sorted(common_paths),
                })
        result[run['id']] = {
            'related': related,
            'decisions': sorted(issues & resolved),
        }
        history.append((run['id'], issues, paths))
    return result
