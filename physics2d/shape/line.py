import math
from typing import TYPE_CHECKING

from constants import ALMOST_ZERO, HALF_PIXEL, PI
from factories.theme import White
from model.base import PointF, Slope, VectorF
from model.theme import RGB, Theme
from physics2d.model.shared import BoundingBox, RenderInfo
from physics2d.shape.base import Shape
from utils import (
    GetLineEquationResponse,
    distance_from_line_to_point,
    get_angle_from_slope,
    get_line_equations,
    get_slope,
)

if TYPE_CHECKING:
    from physics2d.physics2d import Physics2D


class Line(Shape):
    points: tuple[PointF, PointF]
    _original_points: tuple[PointF, PointF]
    thickness: float

    _pulsate_freq: float
    _pulsate_amplitude: float

    _thickness_gradient_threshold: float | None

    def __init__(
        self,
        points: tuple[PointF, PointF],
        engine: "Physics2D",
        theme: Theme,
        secondary_theme: Theme | None = None,
        color_gradient_exponent: float = 1,
        thickness: float = 1,
        angle: float = 0,
        affected_by_gravity: bool = False,
        initial_velocity: VectorF = VectorF(0, 0),
        initial_angular_velocity: float = 0,
        own_gravity: float | None = None,
        floating_multi: float = 0,
        density: float = 1,
        render_behind_player: bool = False,
        pulsate_freq: float = 0,
        pulsate_amplitude: float = 0,
        thickness_gradient_threshold: float | None = None,
        name: str = "Line",
    ):
        self.points = points
        self._original_points = points
        self.thickness = thickness
        self.density = density
        self.volume = abs(points[0] - points[1]) * thickness
        self.weight = self.volume * density
        self.render_behind_player = render_behind_player
        self._pulsate_freq = pulsate_freq
        self._pulsate_amplitude = pulsate_amplitude
        self._thickness_gradient_threshold = (
            min(max(thickness_gradient_threshold, 0), 1)
            if thickness_gradient_threshold is not None
            else None
        )

        self._update_center_of_mass()
        super().__init__(
            engine=engine,
            theme=theme,
            angle=angle,
            affected_by_gravity=affected_by_gravity,
            initial_velocity=initial_velocity,
            initial_angular_velocity=initial_angular_velocity,
            own_gravity=own_gravity,
            secondary_theme=secondary_theme,
            floating_multi=floating_multi,
            center_of_mass=self.center_of_mass,
            name=name,
            volume=self.volume,
            density=density,
            color_gradient_exponent=color_gradient_exponent,
        )

    def as_vector(self) -> VectorF:
        return (self.points[1] - self.points[0]).as_vector()

    def _update_center_of_mass(self) -> None:
        self.center_of_mass = PointF(
            (self.points[0].x + self.points[1].x) / 2,
            (self.points[0].y + self.points[1].y) / 2,
        )

    def do_your_thing(self) -> None:
        self._pulsate()
        self._apply_movement()

    def _move_by(self, vector: VectorF) -> None:
        self.points = (self.points[0] + vector, self.points[1] + vector)
        self._update_center_of_mass()

    def would_collide_with(self, colliding_shape: Shape):
        if not self.is_collideable or not colliding_shape.is_collideable:
            return
        # TODO: implement

    def get_bounding_box(self) -> BoundingBox:
        start, end = self.points
        return BoundingBox(
            min_x=min(start.x, end.x) - self.thickness,
            min_y=min(start.y, end.y) - self.thickness,
            max_x=max(start.x, end.x) + self.thickness,
            max_y=max(start.y, end.y) + self.thickness,
        )

    def get_render_info(self) -> list[RenderInfo]:
        piece_info = []
        min_x, max_x = sorted(
            (
                self.points[0].x,
                self.points[1].x,
            )
        )
        min_y, max_y = sorted(
            (
                self.points[0].y,
                self.points[1].y,
            )
        )

        # eq = self._get_equations()
        x_range = range(math.floor(min_x - self.thickness), math.ceil(max_x + self.thickness))

        for x in x_range:
            # TODO: fix this optimization
            # prev_y = eq.get_y(x - self.thickness)
            # next_y = eq.get_y(x + self.thickness)
            # local_min_y = max(min_y, (min(prev_y, next_y)))
            # local_max_y = min(max_y, (max(prev_y, next_y)))

            # y_range = range(
            #     math.floor(local_min_y - self.thickness), math.ceil(local_max_y + self.thickness)
            # )

            y_range = range(math.floor(min_y - self.thickness), math.ceil(max_y + self.thickness))

            for _, y in enumerate(y_range):
                distance = self.get_distance_to_point(PointF(x + HALF_PIXEL, y + HALF_PIXEL))

                if distance > self.thickness:
                    continue

                _d = distance / (abs(self.thickness) or ALMOST_ZERO)
                if self._thickness_gradient_threshold:
                    _d = (
                        (_d - self._thickness_gradient_threshold)
                        / (1 - self._thickness_gradient_threshold)
                        if _d > self._thickness_gradient_threshold
                        else 1
                        if _d > (1 - self._thickness_gradient_threshold)
                        else 0
                    )

                piece_info.append(
                    RenderInfo(
                        distance_to_pixel_center=_d,
                        color=self._get_color(x, y),
                        point=PointF(x, y),
                    )
                )

        return piece_info

    def get_distance_to_point(self, point: PointF) -> float:
        return distance_from_line_to_point(self.points, point).distance

    def rotate_by_angle(
        self,
        new_angle: float,
        axis: PointF | None = None,
        additive: bool = True,
    ) -> None:
        _axis = axis or self.center_of_mass

        point1 = self.points[0] if additive else self._original_points[0]
        point2 = self.points[1] if additive else self._original_points[1]

        self.points = (
            point1.rotate_2d(new_angle, _axis),
            point2.rotate_2d(new_angle, _axis),
        )
        self.angle = new_angle

    def rotate(self, axis: PointF | None = None) -> None:
        new_angle = 0

        if self.angular_velocity != 0:
            distance_from_center_to_farthest_point = abs(
                (axis or self.center_of_mass) - self.points[0]
            )
            new_angle = self.angular_velocity / (
                distance_from_center_to_farthest_point or ALMOST_ZERO
            )

        if not new_angle:
            return

        self.rotate_by_angle(
            new_angle=math.radians(new_angle),  # TODO: this transformation is wrong!
            axis=axis,
        )

    def get_slope(self) -> Slope:
        return get_slope(*self.points)

    def get_angle(self) -> float:
        return get_angle_from_slope(self.get_slope())

    def is_in_hitbox_area(self, point: PointF, offset: float = 0) -> bool:
        p1, p2 = self.points
        x1, x2 = sorted((p1.x, p2.x))
        y1, y2 = sorted((p1.y, p2.y))
        total_offset = self.thickness + offset
        return (
            point.x >= x1 - total_offset
            and point.x <= x2 + total_offset
            and point.y >= y1 - total_offset
            and point.y <= y2 + total_offset
        )

    _pulsate_counter: float = 0

    def _pulsate(self) -> None:
        if self._pulsate_freq == 0 or self._pulsate_amplitude == 0:
            return

        self._pulsate_counter = (self._pulsate_counter + self._pulsate_freq) % (2 * PI)
        self.thickness += math.sin(self._pulsate_counter) * self._pulsate_amplitude

    def _get_color(self, x: int | None = None, y: int | None = None) -> RGB:
        if not self.secondary_theme:
            return self.theme.color or White()

        # check which direction is the widest (literally the same as rectangle)
        vertex_1, vertex_2 = self.points
        width = abs(vertex_1.x - vertex_2.x)
        height = abs(vertex_1.y - vertex_2.y)

        apply_gradient_horizontally: bool = width >= height
        if (
            apply_gradient_horizontally
            and x is None
            or not apply_gradient_horizontally
            and y is None
        ):
            raise IndexError("What's wrong with you?")

        color_ratio: float = (
            abs(vertex_1.x - x) / width
            if apply_gradient_horizontally and x is not None
            else abs(vertex_1.y - y) / height
            if y is not None
            else 0
        ) ** self._color_gradient_exponent

        color: RGB = (self.theme.color or White()).blend(
            self.secondary_theme.color or White(), color_ratio
        )

        return color

    def _get_equations(self) -> GetLineEquationResponse:
        return get_line_equations(self.points[0], self.points[1])

    def _apply_movement(self) -> None:
        self._float_around()
        self.rotate()
        self._pulsate()

        if not any(a != 0 for a in self.velocity):
            return

        self.points = (
            (self.points[0] + self.velocity),
            (self.points[1] + self.velocity),
        )
        self._update_center_of_mass()
