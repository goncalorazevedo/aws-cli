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
import datetime
from decimal import Decimal

import pytest

from awscli.toon import TOONEncoder
from awscli.utils import json_encoder


@pytest.fixture
def encoder():
    return TOONEncoder(default=json_encoder)


@pytest.mark.parametrize(
    'value, expected',
    [
        (None, 'null'),
        (True, 'true'),
        (False, 'false'),
        (42, '42'),
        (-7, '-7'),
        (1.5, '1.5'),
        (1.0, '1'),
        (1e-7, '0.0000001'),
        (1e20, '100000000000000000000'),
        (-0.0, '0'),
        (float('nan'), 'null'),
        (float('inf'), 'null'),
        (Decimal('3.140'), '3.14'),
        ('hello', 'hello'),
        ('hello world', 'hello world'),
    ],
)
def test_encode_root_primitive(encoder, value, expected):
    assert encoder.encode(value) == expected


@pytest.mark.parametrize(
    'value, expected',
    [
        ('', '""'),
        (' padded', '" padded"'),
        ('padded ', '"padded "'),
        ('true', '"true"'),
        ('false', '"false"'),
        ('null', '"null"'),
        ('42', '"42"'),
        ('05', '"05"'),
        ('-1.5e3', '"-1.5e3"'),
        ('-', '"-"'),
        ('-flag', '"-flag"'),
        ('a,b', '"a,b"'),
        ('a:b', '"a:b"'),
        ('[x]', '"[x]"'),
        ('{x}', '"{x}"'),
        ('say "hi"', '"say \\"hi\\""'),
        ('back\\slash', '"back\\\\slash"'),
        ('line\nbreak', '"line\\nbreak"'),
        ('tab\there', '"tab\\there"'),
        ('arn/with.dots_and-dash', 'arn/with.dots_and-dash'),
    ],
)
def test_string_quoting(encoder, value, expected):
    assert encoder.encode({'k': value}) == f'k: {expected}'


@pytest.mark.parametrize(
    'key, expected',
    [
        ('Name', 'Name'),
        ('_private', '_private'),
        ('dotted.key', 'dotted.key'),
        ('with space', '"with space"'),
        ('1leading', '"1leading"'),
        ('dash-key', '"dash-key"'),
        ('', '""'),
    ],
)
def test_key_quoting(encoder, key, expected):
    assert encoder.encode({key: 1}) == f'{expected}: 1'


def test_empty_object_encodes_to_empty_string(encoder):
    assert encoder.encode({}) == ''


def test_nested_objects(encoder):
    value = {'Bucket': {'Name': 'b', 'Owner': {'Id': 'abc'}}, 'Empty': {}}
    assert encoder.encode(value) == (
        'Bucket:\n  Name: b\n  Owner:\n    Id: abc\nEmpty:'
    )


def test_primitive_array_is_inline(encoder):
    value = {'TableNames': ['a', 'b c', '1', None, 2]}
    assert encoder.encode(value) == 'TableNames[5]: a,b c,"1",null,2'


def test_empty_array(encoder):
    assert encoder.encode({'Items': []}) == 'Items[0]:'


def test_root_array(encoder):
    assert encoder.encode(['a', 'b']) == '[2]: a,b'


def test_uniform_objects_are_tabular(encoder):
    value = {
        'Users': [
            {'UserName': 'alice', 'Id': 1, 'Admin': True},
            {'Admin': False, 'Id': 2, 'UserName': 'bob, jr'},
        ]
    }
    # Column order follows the first element.
    assert encoder.encode(value) == (
        'Users[2]{UserName,Id,Admin}:\n  alice,1,true\n  "bob, jr",2,false'
    )


def test_objects_with_different_keys_are_list_items(encoder):
    value = {'Items': [{'a': 1}, {'b': 2}]}
    assert encoder.encode(value) == 'Items[2]:\n  - a: 1\n  - b: 2'


def test_objects_with_nested_values_are_list_items(encoder):
    value = {
        'Instances': [
            {
                'InstanceId': 'i-1',
                'State': {'Name': 'running'},
                'Tags': [{'Key': 'env', 'Value': 'prod'}],
            }
        ]
    }
    assert encoder.encode(value) == (
        'Instances[1]:\n'
        '  - InstanceId: i-1\n'
        '    State:\n'
        '      Name: running\n'
        '    Tags[1]{Key,Value}:\n'
        '      env,prod'
    )


def test_list_item_first_field_nested_content_is_indented(encoder):
    value = {
        'Items': [{'Tags': [{'k': 'a', 'v': 1}], 'Name': 'n'}],
        'Others': [{'Meta': {'x': 1}, 'Id': 2}],
    }
    assert encoder.encode(value) == (
        'Items[1]:\n'
        '  - Tags[1]{k,v}:\n'
        '      a,1\n'
        '    Name: n\n'
        'Others[1]:\n'
        '  - Meta:\n'
        '      x: 1\n'
        '    Id: 2'
    )


def test_mixed_array(encoder):
    value = {'Mixed': [1, {'a': 1}, [1, 2], {}, 'x']}
    assert encoder.encode(value) == (
        'Mixed[5]:\n  - 1\n  - a: 1\n  - [2]: 1,2\n  -\n  - x'
    )


def test_uses_default_for_unknown_types(encoder):
    value = {
        'When': datetime.datetime(2026, 1, 2, 3, 4, 5),
        'Body': b'hi',
    }
    assert encoder.encode(value) == ('When: "2026-01-02T03:04:05"\nBody: aGk=')


def test_unknown_type_without_default_raises():
    with pytest.raises(TypeError):
        TOONEncoder().encode({'x': object()})
