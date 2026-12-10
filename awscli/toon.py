# Copyright 2026 Amazon.com, Inc. or its affiliates. All Rights Reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License"). You
# may not use this file except in compliance with the License. A copy of
# the License is located at
#
#     http://aws.amazon.com/apache2.0/
#
# or in the "license" file accompanying this file. This file is
# distributed on an "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF
# ANY KIND, either express or implied. See the License for the specific
# language governing permissions and limitations under the License.
"""Encoder for TOON (Token-Oriented Object Notation).

Implements the encoding side of the TOON spec
(https://github.com/toon-format/spec) using the default comma delimiter
and two-space indentation:

* Objects are written as indented ``key: value`` lines.
* Arrays of primitives are written inline: ``key[3]: a,b,c``.
* Arrays of objects that share the same keys and hold only primitive
  values are written as tables: ``key[2]{id,name}:`` followed by one
  row per element.
* Any other array is written as ``- `` list items.
"""

import math
import re
from decimal import Decimal

_NUMERIC_LIKE = re.compile(r'^-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?$')
_UNQUOTED_KEY = re.compile(r'^[A-Za-z_][A-Za-z0-9_.]*$')
_STRUCTURAL_CHARS = frozenset(':"\\[]{}')
_RESERVED_LITERALS = frozenset(['true', 'false', 'null'])
_ESCAPES = {'\\': '\\\\', '"': '\\"', '\n': '\\n', '\r': '\\r', '\t': '\\t'}


class TOONEncoder:
    def __init__(self, indent=2, delimiter=',', default=None):
        self._indent = ' ' * indent
        self._delimiter = delimiter
        self._default = default

    def encode(self, value):
        """Return ``value`` encoded as a TOON document, without a final
        newline. An empty object encodes to an empty string."""
        value = self._normalize(value)
        lines = []
        if isinstance(value, dict):
            self._encode_fields(value, 0, lines)
        elif isinstance(value, list):
            self._encode_array(None, value, 0, lines)
        else:
            lines.append(self._encode_primitive(value))
        return '\n'.join(lines)

    def _normalize(self, value):
        # Convert everything to dict/list/primitive up front so that the
        # tabular-array check only ever sees JSON-like data.
        if isinstance(value, dict):
            return {str(k): self._normalize(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [self._normalize(v) for v in value]
        if value is None or isinstance(
            value, (bool, int, float, Decimal, str)
        ):
            return value
        if self._default is None:
            raise TypeError(
                f'Object of type {type(value).__name__} is not '
                'TOON serializable'
            )
        return self._normalize(self._default(value))

    def _is_primitive(self, value):
        return not isinstance(value, (dict, list))

    def _line(self, depth, content):
        return f'{self._indent * depth}{content}'

    # Objects

    def _encode_fields(self, obj, depth, lines):
        for key, value in obj.items():
            self._encode_field(key, value, depth, lines)

    def _encode_field(
        self, key, value, depth, lines, prefix='', child_depth=None
    ):
        if child_depth is None:
            child_depth = depth + 1
        encoded_key = self._encode_key(key)
        if isinstance(value, dict):
            lines.append(self._line(depth, f'{prefix}{encoded_key}:'))
            self._encode_fields(value, child_depth, lines)
        elif isinstance(value, list):
            self._encode_array(
                encoded_key, value, depth, lines, prefix, child_depth
            )
        else:
            primitive = self._encode_primitive(value)
            lines.append(
                self._line(depth, f'{prefix}{encoded_key}: {primitive}')
            )

    # Arrays

    def _encode_array(
        self, encoded_key, arr, depth, lines, prefix='', child_depth=None
    ):
        if child_depth is None:
            child_depth = depth + 1
        key = encoded_key or ''
        length = len(arr)
        if not arr:
            lines.append(self._line(depth, f'{prefix}{key}[0]:'))
        elif all(self._is_primitive(item) for item in arr):
            values = self._join_primitives(arr)
            lines.append(
                self._line(depth, f'{prefix}{key}[{length}]: {values}')
            )
        else:
            fields = self._get_tabular_fields(arr)
            if fields is not None:
                header = self._delimiter.join(
                    self._encode_key(f) for f in fields
                )
                lines.append(
                    self._line(depth, f'{prefix}{key}[{length}]{{{header}}}:')
                )
                for row in arr:
                    values = self._join_primitives(row[f] for f in fields)
                    lines.append(self._line(child_depth, values))
            else:
                lines.append(self._line(depth, f'{prefix}{key}[{length}]:'))
                for item in arr:
                    self._encode_list_item(item, child_depth, lines)

    def _get_tabular_fields(self, arr):
        # An array is tabular when every element is a non-empty object,
        # all elements have the same keys, and every value is primitive.
        # Column order follows the first element.
        first = arr[0]
        if not isinstance(first, dict) or not first:
            return None
        fields = list(first)
        field_set = set(fields)
        for item in arr:
            if not isinstance(item, dict) or set(item) != field_set:
                return None
            if not all(self._is_primitive(v) for v in item.values()):
                return None
        return fields

    def _encode_list_item(self, item, depth, lines):
        if isinstance(item, dict):
            if not item:
                lines.append(self._line(depth, '-'))
                return
            # The first field goes on the hyphen line. Its nested content
            # is indented past the remaining fields, which line up with
            # the first key.
            items = iter(item.items())
            first_key, first_value = next(items)
            self._encode_field(
                first_key,
                first_value,
                depth,
                lines,
                prefix='- ',
                child_depth=depth + 2,
            )
            for key, value in items:
                self._encode_field(key, value, depth + 1, lines)
        elif isinstance(item, list):
            self._encode_array(None, item, depth, lines, prefix='- ')
        else:
            primitive = self._encode_primitive(item)
            lines.append(self._line(depth, f'- {primitive}'))

    # Primitives

    def _join_primitives(self, values):
        return self._delimiter.join(self._encode_primitive(v) for v in values)

    def _encode_primitive(self, value):
        if value is None:
            return 'null'
        if isinstance(value, bool):
            return 'true' if value else 'false'
        if isinstance(value, (int, float, Decimal)):
            return self._encode_number(value)
        return self._encode_string(value)

    def _encode_number(self, value):
        if isinstance(value, int):
            return str(value)
        if isinstance(value, float):
            if math.isnan(value) or math.isinf(value):
                return 'null'
            value = Decimal(repr(value))
        if not value.is_finite():
            return 'null'
        if value == 0:
            # Also turns -0 into 0.
            return '0'
        # Canonical decimal form: no exponent, no trailing zeros.
        text = format(value, 'f')
        if '.' in text:
            text = text.rstrip('0').rstrip('.')
        return text

    def _encode_string(self, value):
        if self._needs_quotes(value):
            return self._quote(value)
        return value

    def _encode_key(self, key):
        if _UNQUOTED_KEY.match(key):
            return key
        return self._quote(key)

    def _needs_quotes(self, value):
        return (
            value == ''
            or value != value.strip()
            or value in _RESERVED_LITERALS
            or value.startswith('-')
            or _NUMERIC_LIKE.match(value) is not None
            or self._delimiter in value
            or any(c in _STRUCTURAL_CHARS or c < ' ' for c in value)
        )

    def _quote(self, value):
        escaped = ''.join(_ESCAPES.get(c, c) for c in value)
        return f'"{escaped}"'
