"""Lossless dictionary encoding for the public catalogue; local reports stay readable."""

import json


def unpack_payload(payload):
    """Read both legacy offer objects and schema 4 dictionary columns."""
    if isinstance(payload.get('offers'), list):
        return payload
    count = payload.get('offer_count')
    columns = payload.get('offer_columns')
    if (payload.get('schema_version') != 4 or type(count) is not int or count < 0
            or not isinstance(columns, dict)):
        raise ValueError('Unsupported catalogue data format')
    rows = [{} for _ in range(count)]
    for field, column in columns.items():
        values, indices = column.get('values'), column.get('indices')
        if not isinstance(values, list) or not isinstance(indices, list) or len(indices) != count:
            raise ValueError(f'Invalid catalogue column: {field}')
        for row, index in zip(rows, indices):
            if type(index) is not int or not -1 <= index < len(values):
                raise ValueError(f'Invalid catalogue value index: {field}')
            if index != -1:
                row[field] = values[index]
    result = {k:v for k,v in payload.items() if k not in {'offer_columns', 'offer_count'}}
    return dict(result, schema_version=3, offers=rows)


def pack_payload(payload):
    """Deduplicate values per field without changing row order, types or missing fields."""
    payload = unpack_payload(payload)
    rows = payload['offers']
    columns = {}
    for field in dict.fromkeys(field for row in rows for field in row):
        values, indices, lookup = [], [], {}
        for row in rows:
            if field not in row:
                indices.append(-1)
                continue
            value = row[field]
            key = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
            if key not in lookup:
                lookup[key] = len(values)
                values.append(value)
            indices.append(lookup[key])
        columns[field] = {'values': values, 'indices': indices}
    result = {k:v for k,v in payload.items() if k != 'offers'}
    return dict(result, schema_version=4, offer_count=len(rows), offer_columns=columns)
