from dataclasses import dataclass
from itertools import chain
from typing import TYPE_CHECKING

from model.base import PointF, VectorF
from model.theme import RGB
from physics2d.constants import DEFAULT_GRAVITY_ACCELERATION
from physics2d.entities.base import PhysicsEntity
from physics2d.entities.crosshair import Crosshair
from physics2d.entities.enemy import Enemy
from physics2d.entities.equipment.projectile import Projectile
from physics2d.entities.player_blob import PlayerBlob
from physics2d.entities.three_dee_enemy import ThreeDeeEnemy
from physics2d.model.shared import BackgroundGenerator, RenderInfo
from physics2d.pickable.base import Pickable
from physics2d.scenario.background import Background
from physics2d.scenario.model import Event, Milestone
from physics2d.shape.base import Shape
from physics2d.shape.particle.arrow import Arrow
from physics2d.shape.particle.base import Particle
from utils import random_offset

if TYPE_CHECKING:
    from physics2d.entities.equipment.projectile import Projectile
    from physics2d.physics2d import Physics2D


@dataclass
class GetEnemiesInRangeRes:
    enemy: Enemy
    distance: float


@dataclass
class GetProjectilesInRangeRes:
    projectile: Projectile
    distance: float


_ARROW_COLOR = RGB(255, 255, 150, opacity=1)


class Scenario:
    name: str

    timeline: list[Milestone]

    background: Background

    fg_shapes: list[Shape]
    bg_shapes: list[Shape]
    solid_shapes: list[Shape]
    # absolutely positioned:
    overlay_shapes: list[Shape]

    projectiles: list[Projectile]
    enemy_projectiles: list[Projectile]

    pickables: list[Pickable]

    # TODO: add _debug_pieces, for angle lines, etc

    player: PlayerBlob
    crosshair: Crosshair

    curr_objective: "PhysicsEntity | PointF | None"
    objective_arrow: Arrow | None

    enemies: list[Enemy]
    three_dee_enemies: list[ThreeDeeEnemy]

    gravity_acceleration: float

    # Global scenario counter
    _game_tick: int

    def __init__(
        self,
        name: str,
        background_gen: BackgroundGenerator,
        enemies: list[Enemy],
        engine: "Physics2D",
        player: PlayerBlob,
        player_initial_position: PointF,
        fg_shapes: list[Shape] = [],
        bg_shapes: list[Shape] = [],
        solid_shapes: list[Shape] = [],
        overlay_shapes: list[Shape] = [],
        three_dee_enemies: list[ThreeDeeEnemy] = [],
        pickables: list[Pickable] = [],
        timeline: list[Milestone] = [],
        initial_objective: "PointF | PhysicsEntity | None" = None,
    ):
        self._game_tick = 0
        self.name = name
        self.engine = engine
        self.enemies = enemies
        self.fg_shapes = fg_shapes
        self.bg_shapes = bg_shapes
        self.solid_shapes = solid_shapes
        self.three_dee_enemies = three_dee_enemies
        self.overlay_shapes = overlay_shapes
        self.pickables = pickables
        self.timeline = timeline
        self.curr_objective = initial_objective
        self.objective_arrow = None

        for p in self.solid_shapes:
            p.is_collideable = True

        self.gravity_acceleration = DEFAULT_GRAVITY_ACCELERATION

        self._init_player(player, player_initial_position)

        self.crosshair = Crosshair(engine)

        self.projectiles = []
        self.enemy_projectiles = []

        self.background = background_gen(engine)
        self._compute_grouped_timeline_events()

    def set_objective(self, objective: PhysicsEntity | PointF) -> None:
        self.curr_objective = objective
        # Resets it
        self.objective_arrow = None

    def remove_objective(self) -> None:
        self.objective_arrow = None
        self.curr_objective = None

    def do_your_thing(self) -> None:
        self.player.do_your_thing()
        self.crosshair.do_your_thing()
        self._handle_objective()
        self._handle_timeline()

        for entity in chain(
            self.fg_shapes,
            self.bg_shapes,
            self.solid_shapes,
            self.overlay_shapes,
            self.projectiles,
            self.enemy_projectiles,
            self.enemies,
            self.three_dee_enemies,
            self.pickables,
        ):
            entity.do_your_thing()

        self._particle_lifetime_cleanup()
        self._game_tick += 1

    def _build_objective_arrow(self) -> Arrow:
        direction_to_objective: VectorF = self._get_direction_to_objective()
        res = self.engine.get_resolution()
        _MIDDLE_OF_SCREEN = 0.5 * PointF(*res)
        _LOWER_RIGHT_CORNER = PointF(res.x - 16, 16)
        _LOWER_LEFT_CORNER = PointF(16, 16)

        return Arrow(
            engine=self.engine,
            color=_ARROW_COLOR,
            position=_LOWER_LEFT_CORNER,
            # position=_MIDDLE_OF_SCREEN,
            angle=direction_to_objective.get_angle(),
            scale_factor=1,
            thickness=1.5,
            pulsate_amplitude=0.1,
            pulsate_freq=0.2,
        )

    def _ensure_objective_arrow(self) -> None:
        if not self.curr_objective:
            raise ValueError("self.curr_objective_position is missing")

        if not self.objective_arrow:
            self.objective_arrow = self._build_objective_arrow()

        if self.objective_arrow not in self.engine.scenario.overlay_shapes:
            self.engine.scenario.overlay_shapes.append(self.objective_arrow)

    def _get_direction_to_objective(self) -> VectorF:
        p1 = (
            self.curr_objective.position - self.engine.screen_corner
            if isinstance(self.curr_objective, PhysicsEntity)
            else self.curr_objective
            if isinstance(self.curr_objective, PointF)
            else PointF(0, 0)
        )

        p2 = (
            (self.engine.screen_corner + PointF(16, 16)) if self.objective_arrow else p1
        )  # TODO: fix stupid ternary
        return (p1 - p2).as_vector()

    def _hide_objective_arrow(self) -> None:
        self.engine.scenario.overlay_shapes = [
            s for s in self.engine.scenario.overlay_shapes if s is not self.objective_arrow
        ]

    def _handle_objective(self) -> None:
        if not self.curr_objective or (
            self.curr_objective and self.engine.is_in_screen(self.curr_objective)
        ):
            return self._hide_objective_arrow()

        self._ensure_objective_arrow()

        if not self.objective_arrow:
            raise

        self.objective_arrow.set_angle(self._get_direction_to_objective().get_angle())
        self.objective_arrow.do_your_thing()

    def _init_player(
        self,
        player: PlayerBlob,
        player_initial_position: PointF,
    ) -> None:
        self.player = player
        _delta: VectorF = (player_initial_position - self.player.position).as_vector()
        self.player._move_by(_delta)
        self.engine.screen_corner += _delta

    def center_screen(self) -> None:
        x_res, y_res = self.engine.get_resolution()
        self.engine.screen_corner = self.player.position - VectorF(x_res / 2, y_res / 2)

    def _particle_lifetime_cleanup(self) -> None:
        def _remove_dead_particles(arr: list[Shape]) -> list[Shape] | None:
            filtered = [
                p
                for p in arr
                if not isinstance(p, Particle) or p.life_time is None or p.life_time > 0
            ]

            if len(filtered) < len(arr):
                arr[:] = filtered

        _remove_dead_particles(self.bg_shapes)
        _remove_dead_particles(self.fg_shapes)
        _remove_dead_particles(self.solid_shapes)
        _remove_dead_particles(self.overlay_shapes)

        for p in chain(self.projectiles, self.enemy_projectiles):
            if p.life_time is not None and p.life_time <= 0:
                p.hit()

    def now(self) -> int:
        """Get the current game tick"""
        return self._game_tick

    def compute_render_info(self) -> None:
        self.background.update()

        jobs = self._get_render_jobs()

        # parallelize work
        all_render_info = self.engine.compute_render_info_batch([entity for entity, _ in jobs])

        for (_, absolute_positioning), render_info in zip(jobs, all_render_info):
            self.handle_render_info(render_info, absolute_positioning)

    # TODO: unify, we need a common class
    def _get_render_jobs(
        self,
    ) -> list[tuple[Shape | Projectile | Enemy | ThreeDeeEnemy, bool]]:
        """What to render this frame, paired with its positioning, in draw order.

        Anything the camera can't see is dropped here, so it never reaches the
        pool in stage A.
        """

        # Foreground gets differentiated treatment. TODO: this is a hack. Do properly
        _render_in_front_of_player: list[Shape] = []
        _render_behind_player: list[Shape] = []

        for shape in self.fg_shapes:
            if shape.render_behind_player:
                _render_behind_player.append(shape)
            else:
                _render_in_front_of_player.append(shape)

        absolutely_positioned = [self.crosshair, *self.overlay_shapes]
        relatively_positioned = [
            *_render_behind_player,
            self.player,
            *_render_in_front_of_player,
            *self.pickables,
            *self.solid_shapes,
            *self.projectiles,
            *self.enemy_projectiles,
            *self.enemies,
            *self.three_dee_enemies,
            *self.bg_shapes,
        ]

        # Two rectangles: world-positioned things are tested against the camera
        # viewport, screen-positioned ones against the screen itself.
        viewport = self.engine.get_viewport()
        screen = self.engine.get_screen_rect()

        return [
            *[(entity, True) for entity in absolutely_positioned],
            *[
                (entity, False)
                for entity in relatively_positioned
                if self.engine.is_worth_rendering(entity, viewport)
            ],
            # Last, so it ends up behind everything else.
            *[
                (shape, True)
                for shape in self.background.get_shapes()
                if self.engine.is_worth_rendering(shape, screen)
            ],
        ]

    def handle_render_info(
        self,
        render_info: list[RenderInfo],
        absolute_positioning=False,
    ) -> None:
        for info in render_info:
            self.engine.add_pixel_info_to_buffer(info, absolute_positioning)

    def get_distance_to_player(
        self,
        subject: "PhysicsEntity",
        calc_distance_to_border: bool = True,
    ) -> float:
        return abs(self.player.position - subject.position) - (
            self.player.radius + subject.radius if calc_distance_to_border else 0
        )

    def get_enemies_in_range(
        self,
        max_range: float,
        subject: "PhysicsEntity | None" = None,
        calc_distance_to_border: bool = False,
    ) -> list[GetEnemiesInRangeRes]:
        possible_victims = [
            GetEnemiesInRangeRes(enemy, distance)
            # TODO: do we need it sorted?
            for enemy, distance in sorted(
                [
                    (
                        e,
                        abs((subject.center if subject else self.player.center) - (e.center))
                        - (e.radius if calc_distance_to_border else 0),
                    )
                    for e in self.enemies
                ],
                key=lambda v: v[1],
            )
            if distance < max_range
        ]
        return possible_victims

    def get_projectiles_in_range(
        self,
        max_range: float,
        subject: "PhysicsEntity",
        calc_distance_to_border: bool = False,
        size_above: float = 0,
    ) -> list[GetProjectilesInRangeRes]:
        subject_is_enemy = isinstance(subject, Enemy) or (
            isinstance(subject, Projectile) and subject.is_enemy
        )
        center = subject.center if subject else self.player.center
        possible_victims = [
            GetProjectilesInRangeRes(proj, distance)
            # TODO: do we need it sorted?
            for proj, distance in sorted(
                [
                    (
                        e,
                        abs((center) - (e.center)) - (e.radius if calc_distance_to_border else 0),
                    )
                    for e in (self.projectiles if subject_is_enemy else self.enemy_projectiles)
                ],
                key=lambda v: (-v[0].size, v[1]),
            )
            if distance < max_range and proj is not subject and proj.size > size_above
        ]
        return possible_victims

    def add_to_fg_or_bg_randomly(self, entity: "PhysicsEntity") -> None:
        if random_offset() > 0:
            self.fg_shapes.append(entity)
        else:
            self.bg_shapes.append(entity)

    #######################################
    _grouped_timeline_events: dict[int, list[Event]]

    def _handle_timeline(self) -> None:
        if len(self.timeline) == 0:
            return

        curr_gametick = self.now()

        if curr_gametick in self._grouped_timeline_events:
            for event in self._grouped_timeline_events[curr_gametick]:
                for position in event.positions:
                    event.spawner(self.engine, position)

    def _compute_grouped_timeline_events(self) -> None:
        self._grouped_timeline_events = {}

        for milestone in self.timeline:
            if self._grouped_timeline_events.get(milestone.game_tick):
                self._grouped_timeline_events[milestone.game_tick] += milestone.events
            else:
                self._grouped_timeline_events[milestone.game_tick] = milestone.events
