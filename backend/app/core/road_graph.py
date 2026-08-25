import networkx as nx
from typing import List, Dict, Optional, Tuple, Any
from sqlalchemy.orm import Session
from backend.app.models.road_connection import RoadConnection
from backend.app.models.camera import Camera

class RoadNetworkGraph:
    """NetworkX-based representation of the urban road and camera network."""

    def __init__(self):
        self.graph = nx.DiGraph()
        self._init_default_graph()

    def _init_default_graph(self):
        """Initializes the default Karur road network graph for 4 cameras (A, B, C, D)."""
        self.graph.clear()

        # Nodes (Cameras)
        cameras = [
            {"id": "CAM_A", "name": "Gandhigramam", "lat": 10.9575, "lon": 78.0768},
            {"id": "CAM_B", "name": "Sungagate", "lat": 10.9632, "lon": 78.0815},
            {"id": "CAM_C", "name": "Thanthonimalai Arch", "lat": 10.9380, "lon": 78.0850},
            {"id": "CAM_D", "name": "Karur Center", "lat": 10.9601, "lon": 78.0874},
        ]
        for cam in cameras:
            self.graph.add_node(
                cam["id"],
                name=cam["name"],
                lat=cam["lat"],
                lon=cam["lon"]
            )

        # Default Karur Road Edges (Bidirectional corridors)
        # 1. A <-> B: Gandhigramam <-> Sungagate (Karur Bypass Rd, ~3.2 km, ~5.5 min)
        # 2. B <-> C: Sungagate <-> Thanthonimalai Arch (Salem-Karur-Dindigul Rd, ~4.5 km, ~8.0 min)
        # 3. B <-> D: Sungagate <-> Karur Center (Kovai Main Rd, ~2.0 km, ~4.0 min)
        # 4. C <-> D: Thanthonimalai <-> Karur Center (Thanthonimalai Rd, ~3.5 km, ~6.5 min)
        edges = [
            ("CAM_A", "CAM_B", "Karur Bypass Road", 3.2, 5.5, 60.0),
            ("CAM_B", "CAM_A", "Karur Bypass Road", 3.2, 5.5, 60.0),
            ("CAM_B", "CAM_C", "Salem-Karur-Dindigul Road", 4.5, 8.0, 50.0),
            ("CAM_C", "CAM_B", "Salem-Karur-Dindigul Road", 4.5, 8.0, 50.0),
            ("CAM_B", "CAM_D", "Kovai Main Road", 2.0, 4.0, 40.0),
            ("CAM_D", "CAM_B", "Kovai Main Road", 2.0, 4.0, 40.0),
            ("CAM_C", "CAM_D", "Thanthonimalai Link Road", 3.5, 6.5, 50.0),
            ("CAM_D", "CAM_C", "Thanthonimalai Link Road", 3.5, 6.5, 50.0),
        ]
        for u, v, road, dist, time_min, max_speed in edges:
            self.graph.add_edge(
                u, v,
                road_name=road,
                distance_km=dist,
                expected_travel_time_min=time_min,
                max_speed_kmh=max_speed
            )

    def sync_from_db(self, db: Session):
        """Syncs the graph nodes and edges with database tables."""
        try:
            cameras = db.query(Camera).all()
            if cameras:
                for cam in cameras:
                    self.graph.add_node(
                        cam.camera_id,
                        name=cam.camera_name,
                        lat=cam.latitude,
                        lon=cam.longitude
                    )

            connections = db.query(RoadConnection).all()
            if connections:
                self.graph.remove_edges_from(list(self.graph.edges()))
                for conn in connections:
                    self.graph.add_edge(
                        conn.from_camera,
                        conn.to_camera,
                        road_name=conn.road_name,
                        distance_km=conn.distance_km,
                        expected_travel_time_min=conn.expected_travel_time_min,
                        max_speed_kmh=conn.max_speed_kmh
                    )
        except Exception as e:
            print(f"[RoadGraph] Error syncing from DB: {e}")

    def has_node(self, node: str) -> bool:
        return self.graph.has_node(node)

    def has_direct_edge(self, u: str, v: str) -> bool:
        return self.graph.has_edge(u, v)

    def get_edge_data(self, u: str, v: str) -> Optional[Dict[str, Any]]:
        if self.graph.has_edge(u, v):
            return self.graph.get_edge_data(u, v)
        return None

    def find_shortest_path(self, u: str, v: str) -> Optional[List[str]]:
        """Finds shortest path nodes between two cameras based on distance_km."""
        if not (self.graph.has_node(u) and self.graph.has_node(v)):
            return None
        try:
            return nx.shortest_path(self.graph, source=u, target=v, weight="distance_km")
        except nx.NetworkXNoPath:
            return None

    def get_path_metrics(self, path: List[str]) -> Tuple[float, float, List[str]]:
        """Calculates total distance (km), expected travel time (min), and road names along a node path."""
        total_dist = 0.0
        total_time = 0.0
        roads = []
        for i in range(len(path) - 1):
            u, v = path[i], path[i + 1]
            edge = self.get_edge_data(u, v)
            if edge:
                total_dist += edge.get("distance_km", 0.0)
                total_time += edge.get("expected_travel_time_min", 0.0)
                roads.append(edge.get("road_name", "Unknown Road"))
        return total_dist, total_time, roads

road_graph = RoadNetworkGraph()
