"""Live room fallback uses the rendered canvas; no robot/cloud/MQTT I/O."""
import copy
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest

from test_x10_runtime import bridge_functions


class LiveRoomCoordinatesTest(unittest.TestCase):
    def request(self, rendered_rooms=None):
        fixture_path = Path(__file__).resolve().parents[3] / 'infra/frontend/tests/fixtures/x10-map-state.json'
        fixture = json.loads(fixture_path.read_text())
        live = fixture['robot_live_map']
        saved_map = fixture['map']['current']
        saved_map['rooms'] = fixture['map']['rooms']
        publications = {}
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder) / 'saved.png'
            base.touch()
            saved_map['png'] = str(base)
            index = Path(folder) / 'maps_index.json'
            index.write_text(json.dumps({'current_map_id': 3, 'maps': [saved_map]}))
            meta = {
                'standalone_live_canvas': True,
                'canvas_shift_x_cells': 41, 'canvas_shift_y_cells': 7,
                'canvas_width_cells': 174, 'canvas_height_cells': 253,
                'rooms': rendered_rooms or [],
            }
            client = SimpleNamespace(
                decode_live_map=lambda *a, **kw: (b'frame', copy.deepcopy(live['live_header'])),
                render_live_overlay=lambda *a: ('live.png', meta),
            )
            namespace = bridge_functions([
                'request_live_robot_position', 'find_first_existing_key', 'get_maps_list',
                'get_map_id', 'get_map_name', 'get_map_rooms', 'get_map_png', 'map_world_to_px',
            ], {
                'Path': Path, 'json': json, 'time': time,
                'config': SimpleNamespace(MAP_OUTPUT_DIR=folder),
                'CONFIG': {'maps_index': str(index)},
                'last_state': {}, 'last_live_robot_time': None, 'live_alignment_map_id': None,
                'LIVE_MAP_IV': '',
                'call_action_with_params': lambda *a: {'code': 0, 'out': [{'piid': 1, 'value': 'frame'}]},
                'parse_miio_data': lambda value: value,
                'get_live_map_client': lambda: client,
                'decode_possible_base64': lambda value: value,
                'normalize_rooms': lambda rooms: copy.deepcopy(rooms),
                'publish_robot_and_dock_position': lambda active: None,
                'publish': lambda topic, value, **kw: publications.update({topic: value}),
            })
            namespace['request_live_robot_position']()
        return publications['robot/live_map']

    def test_saved_room_centers_are_projected_onto_standalone_live_canvas(self):
        result = self.request()
        self.assertEqual(result['header']['left'], -5700)
        self.assertEqual(result['header']['top'], -7800)
        kitchen = next(r for r in result['rooms'] if r['name'] == 'Konyha')
        self.assertAlmostEqual(kitchen['center_px']['x'], 105.93)
        self.assertAlmostEqual(kitchen['center_px']['y'], 43.66)
        self.assertEqual(result['rooms_header'], result['header'])

    def test_rendered_live_room_centers_are_not_shifted_twice(self):
        room = {'segment_id': 4, 'name': 'Konyha', 'center_px': {'x': 106, 'y': 44}}
        result = self.request([room])
        self.assertEqual(result['rooms'], [room])
        self.assertEqual(result['rooms_header'], result['header'])


if __name__ == '__main__':
    unittest.main()
