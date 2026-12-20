function finite(value) {
  return value !== null && value !== undefined && Number.isFinite(Number(value));
}

function validHeader(header) {
  return header && finite(header.left) && finite(header.top)
    && finite(header.grid_size) && Number(header.grid_size) > 0;
}

export function worldToMap(position, header) {
  if (!position || !validHeader(header) || !finite(position.x) || !finite(position.y)
    || Number(position.x) === 32767 || Number(position.y) === 32767) return null;
  return {
    ...position,
    x: (Number(position.x) - Number(header.left)) / Number(header.grid_size),
    y: (Number(position.y) - Number(header.top)) / Number(header.grid_size),
  };
}

export function mapToMap(position, source, target) {
  if (!position || !validHeader(source) || !finite(position.x) || !finite(position.y)) return null;
  return worldToMap({
    ...position,
    x: Number(source.left) + Number(position.x) * Number(source.grid_size),
    y: Number(source.top) + Number(position.y) * Number(source.grid_size),
  }, target);
}

export function x10MapOverlays(state, mapId, header, useLiveMap, savedRooms) {
  const sameMap = (position) => position?.map_id != null && mapId != null
    && Number(position.map_id) === Number(mapId);
  const marker = (position) => sameMap(position) ? worldToMap(position, header) : null;
  const liveMap = state?.robot_live_map;
  const savedHeader = state?.map?.current?.header;
  const hasLiveRooms = useLiveMap && Array.isArray(liveMap?.rooms) && liveMap.rooms.length > 0;
  const rooms = hasLiveRooms ? liveMap.rooms : savedRooms;
  // Older retained live frames copied saved room centers when seg_inf was
  // absent. Their centers still belong to the saved canvas, not the live PNG.
  const roomsHeader = hasLiveRooms
    ? liveMap.rooms_header || (liveMap.meta_keys?.includes("seg_inf") ? liveMap.header : savedHeader)
    : savedHeader;
  return {
    robot: marker(state?.robot_position),
    dock: marker(state?.dock_position),
    rooms: (rooms || []).map((room) => ({
      ...room,
      center_px: mapToMap(room.center_px, roomsHeader, header),
    })),
  };
}
