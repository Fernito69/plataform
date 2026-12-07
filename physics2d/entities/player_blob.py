import math
from random import random
from typing import TYPE_CHECKING

from model.base import PointF, VectorF
from model.keyboard import ActionKeys, CheatKeys, MovementKeys
from model.theme import RGB, Theme
from physics2d.entities.base import PhysicsEntity
from physics2d.entities.enemy import Enemy
from physics2d.entities.equipment.thruster import Thruster
from physics2d.entities.equipment.thrusters.basic_thruster import BasicThruster

# from physics2d.entities.equipment.thrusters.chamorro_thruster import ChamorroThruster
from physics2d.entities.equipment.thrusters.meteor_thruster import MeteorThruster
from physics2d.entities.equipment.thrusters.plasma_ball_thruster import PlasmaBallThruster
from physics2d.entities.equipment.thrusters.soapy_thruster import SoapyThruster
from physics2d.entities.equipment.thrusters.sonic_thruster import SonicThruster
from physics2d.entities.equipment.weapon import Weapon

# from physics2d.entities.equipment.weapons.bfg import BFG
# from physics2d.entities.equipment.weapons.death_ray import DeathRay
# from physics2d.entities.equipment.weapons.homing_missile_launcher import HomingMissileLauncher
# from physics2d.entities.equipment.weapons.lightning_gun import LightningGun
from physics2d.entities.equipment.weapons.machine_gun import MachineGun

# from physics2d.entities.equipment.weapons.rocket_launcher import (
#     HeavyRocketLauncher,
#     MicroMissileLauncher,
#     RocketLauncher,
# )
# from physics2d.entities.equipment.weapons.shotgun import Shotgun
# from physics2d.entities.equipment.weapons.zapper import Zapper
from physics2d.model.shared import BoundingBox, RenderInfo
from physics2d.shape.circunference import Circunference
from physics2d.shape.factories.explosion import get_smoke_generator
from physics2d.shape.model.shared import TransitionType
from physics2d.shape.particle.circular_particle import CircularParticle
from player import Player, PlayerStatus
from system import consume_mouse_scroll, on_key_press, on_mouse_press
from utils import random_offset

if TYPE_CHECKING:
    from physics2d.physics2d import Physics2D
    from physics2d.scenario.scenario import Scenario

_MAX_HEALTH = 5000
_PLAYER_RADIUS = 4

_PLAYER_THEME = Theme(color=RGB(122, 23, 255))

_SECONDARY_THEME_INTENSITY = 0.05

_MIN_PLAYER_DISTANCE_TO_SCREEN_BORDER = 20
_GRADIENT_EXPONENT = 0.7
_SPEED_DEFORMATION_FACTOR = 0.03

_NO_FUEL_DECELERATION = 0.08


class PlayerBlob(PhysicsEntity, Player):
    _thrusters: list[Thruster]
    _curr_thruster_index: int = 0
    # TODO: is this used?
    _last_known_direction: VectorF

    _curr_acceleration: VectorF

    _weapons: list[Weapon]
    _curr_weapon_index: int = 0

    def __init__(
        self,
        engine: "Physics2D",
        position: PointF = PointF(0, 0),
        velocity: VectorF = VectorF(0, 0),
        density: float = 1,
        player_number: int = 1,
        lives: int = 3,
        points: int = 0,
        health: float = _MAX_HEALTH,
    ):
        _secondary_theme = Theme(
            color=_PLAYER_THEME.color.copy(intensity=_SECONDARY_THEME_INTENSITY)
            if _PLAYER_THEME.color
            else RGB()
        )
        PhysicsEntity.__init__(
            self,
            name="PlayerBlob",
            engine=engine,
            position=position,
            initial_velocity=velocity,
            density=density,
            size=_PLAYER_RADIUS,
            theme=_PLAYER_THEME,
            secondary_theme=_secondary_theme,
            color_gradient_exponent=_GRADIENT_EXPONENT,
        )
        Player.__init__(
            self,
            player_number=player_number,
            lives=lives,
            points=points,
            health=health,
        )
        self._engine = engine
        self.center = position
        self.position = position
        self.radius = _PLAYER_RADIUS
        self.theme = _PLAYER_THEME
        self.secondary_theme = _secondary_theme
        self.velocity = velocity
        self.is_collideable = True
        self._last_known_direction = velocity
        self.name = "PlayerBlob"
        self._color_gradient_exponent = _GRADIENT_EXPONENT
        self._curr_acceleration = VectorF(0, 0)
        self._weapons = []
        self._thrusters = []

    def do_your_thing(self) -> None:
        if self.health <= 0:
            # die :(
            self.die()

        self.get_curr_thruster().do_your_thing()
        self.get_curr_weapon().do_your_thing()

        self._handle_mouse_input()
        self.handle_keyboard_input()
        self._apply_gravity(self._engine.scenario.gravity_acceleration)
        self._apply_collisions()
        self._apply_movement()
        self._keep_player_in_screen()
        self._handle_current_damage()
        self._handle_speed_deformation()

    def die(self) -> None:
        self.status = PlayerStatus.DEAD

    ##############
    """MOVEMENT"""
    ##############

    def get_curr_thruster(self) -> Thruster:
        return self._thrusters[min(self._curr_thruster_index, len(self._thrusters) - 1)]

    def get_curr_weapon(self) -> Weapon:
        return self._weapons[min(self._curr_weapon_index, len(self._weapons) - 1)]

    def get_aiming_direction(self) -> VectorF:
        _screen_pos = self._engine.screen_corner

        return (
            (
                self._engine.scenario.crosshair.position
                - VectorF(
                    self.position.x - _screen_pos.x,
                    self.position.y - _screen_pos.y,
                )
            )
            .as_vector()
            .unit_vector()
        )

    def get_weapon_position(self) -> PointF:
        return self.center + self.radius * self.get_aiming_direction()

    def init_player(self) -> None:
        e = self._engine
        if not e:
            return

        self._thrusters = [
            BasicThruster(e),
            SoapyThruster(e),
            MeteorThruster(e),
            SonicThruster(e),
            PlasmaBallThruster(e),
            # ChamorroThruster(e),
        ]
        self._curr_thruster_index = 0
        self._weapons = [
            MachineGun(e),
            # Shotgun(e),
            # LightningGun(e),
            # HeavyMachineGun(e),
            # RocketLauncher(e),
            # HomingMissileLauncher(e),
            # HeavyRocketLauncher(e),
            # MicroMissileLauncher(e),
            # Zapper(e),
            # # DeathRay(e),
            # BFG(e),
        ]
        self._curr_weapon_index = 0
        self._set_thruster_theme()

    def receive_damage(self, amount: float) -> None:
        self.health -= amount

    def set_scenario(self, scenario: "Scenario") -> None:
        self._scenario = scenario
        self.init_player()

    def get_bounding_box(self) -> BoundingBox | None:
        box = super().get_bounding_box()
        if box is None:
            return None

        weapon = self.get_weapon_position()
        weapon_radius = self.get_curr_weapon().weapon_radius
        return box.union(
            BoundingBox(
                min_x=weapon.x - weapon_radius,
                min_y=weapon.y - weapon_radius,
                max_x=weapon.x + weapon_radius,
                max_y=weapon.y + weapon_radius,
            )
        )

    def get_render_info(self) -> list[RenderInfo]:
        body_parts = super().get_render_info()
        curr_weapon = self.get_curr_weapon()
        weapon_pos = self.get_weapon_position()
        angle = (weapon_pos - self.position).as_vector().get_angle()

        weapon_parts = Circunference(
            engine=self._engine,
            center=weapon_pos,
            radius=curr_weapon.weapon_radius,
            theme=Theme(color=curr_weapon.color),
            angle=angle,
            x_stretching_factor=curr_weapon.x_factor,
            y_stretching_factor=curr_weapon.y_factor,
        ).get_render_info()

        return weapon_parts + body_parts

    def _cycle_weapon(self, direction: int) -> None:
        self._curr_weapon_index = (self._curr_weapon_index + direction) % len(self._weapons)

    def _has_fuel(self) -> bool:
        return self.get_curr_thruster().has_fuel()

    def _get_max_speed(self) -> float:
        return self.get_curr_thruster().max_speed

    def _get_accel(self) -> float:
        return self.get_curr_thruster().accel

    def _get_decel(self) -> float:
        return self.get_curr_thruster().decel if self._has_fuel() else _NO_FUEL_DECELERATION

    def _decelerate_if_not_thrusting(self) -> None:
        _decel_amount = self._get_decel()
        _max_speed = self._get_max_speed()
        accel: VectorF = VectorF(0, 0)

        def _is_thrusting(mov_key: MovementKeys):
            return self._is_pressed(mov_key) and self._has_fuel()

        if (
            self.velocity.y > 0 and not _is_thrusting(MovementKeys.UP)
        ) or self.velocity.y > _max_speed:
            accel += VectorF(0, -min(_decel_amount, self.velocity.y))

        if (
            self.velocity.y < 0 and not _is_thrusting(MovementKeys.DOWN)
        ) or self.velocity.y < -_max_speed:
            accel += VectorF(0, max(_decel_amount, self.velocity.y))

        if (
            self.velocity.x > 0 and not _is_thrusting(MovementKeys.RIGHT)
        ) or self.velocity.x > _max_speed:
            accel += VectorF(-min(_decel_amount, self.velocity.x), 0)

        if (
            self.velocity.x < 0 and not _is_thrusting(MovementKeys.LEFT)
        ) or self.velocity.x < -_max_speed:
            accel += VectorF(max(_decel_amount, self.velocity.x), 0)

        self._curr_acceleration = accel
        self.velocity += accel

    def _handle_speed_deformation(self) -> None:
        self.angle = self.velocity.get_angle()
        # _factor = _SPEED_DEFORMATION_FACTOR * 30 * abs(self._curr_acceleration)
        _factor = (_SPEED_DEFORMATION_FACTOR * abs(self.velocity)) ** 0.5
        self.y_factor = 1 + _factor
        self.x_factor = 1 - _factor

    def _handle_current_damage(self) -> None:
        _factor = self.health / self._initial_health
        _offset = 0.25

        # TODO: this is sus, do better
        if (1 - _offset) - _factor > (self._engine.scenario.now() * (self.radius / 20)) % 1:
            _fire_color = RGB(
                255 - random() * (40 * _factor),
                255 - random() * 220 * (1 - _factor),
                (1 - random()) * 20,
            ).get_gradient(
                RGB(
                    140,
                    140,
                    140,
                ),
                _factor + _offset / 2,
            )

            _explosion_size = (2.5 - random()) * ((math.log((1 + self.volume / 1500), 2)) + 0.5)
            _fire = CircularParticle(
                origin=self.center + VectorF.random_offset_vector(self.radius * 1.8),
                initial_velocity=self.velocity,
                size=_explosion_size,
                size_change_type=TransitionType.EXPONENTIAL_DECREASE,
                initial_color=_fire_color,
                ending_color=RGB(30, 30, 30),  # smokelike
                life_time=15,
                gravity=-0.07,
                particle_generator=get_smoke_generator(
                    floating_multi=0.2,
                    gravity=-0.04,
                    life_time=30,
                    initial_velocity=VectorF(random_offset() * 0.15, 0),
                    size_factor=0.8,
                    only_fg=True,
                ),
                engine=self._engine,
            )
            self._engine.scenario.fg_shapes[0:0] = [_fire]

    def _apply_gravity(self, gravity_accel: float) -> None:
        # we float freely for now
        pass

    def _apply_collisions(self) -> None:
        # only solid pieces can interact with the player
        # TODO: we should filter by those that are visible on ecreen
        for piece in self._engine.scenario.solid_shapes:
            self.would_collide_with(piece)

        for enemy in self._engine.scenario.enemies:
            self.would_collide_with(enemy)
            for e in enemy.extra_shapes:
                if isinstance(e, Enemy):
                    self.would_collide_with(e)

    def _apply_movement(self) -> None:
        self._move_by(self.velocity)

    def _keep_player_in_screen(self) -> None:
        """Adjusts the screen position in order to keep the player always visible"""
        x_res, y_res = self._engine.get_resolution()
        player_x, player_y, _ = self.position

        if player_x < self._engine.screen_corner.x + _MIN_PLAYER_DISTANCE_TO_SCREEN_BORDER:
            self._engine.screen_corner = PointF(
                round(player_x - _MIN_PLAYER_DISTANCE_TO_SCREEN_BORDER),
                self._engine.screen_corner.y,
            )
        if player_x > self._engine.screen_corner.x + (
            x_res - _MIN_PLAYER_DISTANCE_TO_SCREEN_BORDER
        ):
            self._engine.screen_corner = PointF(
                round(player_x + _MIN_PLAYER_DISTANCE_TO_SCREEN_BORDER - x_res),
                self._engine.screen_corner.y,
            )
        if player_y < self._engine.screen_corner.y + _MIN_PLAYER_DISTANCE_TO_SCREEN_BORDER:
            self._engine.screen_corner = PointF(
                self._engine.screen_corner.x,
                round(player_y - _MIN_PLAYER_DISTANCE_TO_SCREEN_BORDER),
            )
        if player_y > self._engine.screen_corner.y + y_res - _MIN_PLAYER_DISTANCE_TO_SCREEN_BORDER:
            self._engine.screen_corner = PointF(
                self._engine.screen_corner.x,
                round(player_y + _MIN_PLAYER_DISTANCE_TO_SCREEN_BORDER - y_res),
            )

    def _set_thruster_theme(self) -> None:
        thruster_theme = self.get_curr_thruster().player_theme.copy()
        self.theme = thruster_theme
        self._initial_theme = thruster_theme
        self.secondary_theme = thruster_theme.copy(
            color_intensity=_SECONDARY_THEME_INTENSITY,
        )

    def grant_health(self, health: int) -> None:
        self.health = min(_MAX_HEALTH, self.health + health)

    def grant_weapon(self, weapon: Weapon) -> None:
        weapon_idx: int = next(
            (i for i, w in enumerate(self._weapons) if w.name == weapon.name), -1
        )

        if weapon_idx == -1:
            new_idx: int = len(self._weapons)
            self._weapons.append(weapon)
            self._curr_weapon_index = new_idx
        else:
            # grant half the ammo, alla doom
            self._weapons[weapon_idx].add_ammo(round(weapon._ammo / 2))

    ###############
    """  INPUT  """
    ###############

    def handle_keyboard_input(self):
        self._switch_thruster()
        self._move_up()
        self._move_left()
        self._move_right()
        self._move_down()
        self._next_weapon()
        self._previous_weapon()
        self._decelerate_if_not_thrusting()

        # cheats
        self._kill_all_monsters()

    def _handle_mouse_input(self) -> None:
        self._shoot()

        steps = consume_mouse_scroll()

        if steps:
            self._cycle_weapon(steps)

    @on_mouse_press()
    def _shoot(self) -> None:
        self.get_curr_weapon().fire()

    @on_key_press(ActionKeys.NEXT_WEAPON, act_once_per_press=True)
    def _next_weapon(self) -> None:
        self._cycle_weapon(1)

    @on_key_press(ActionKeys.PREVIOUS_WEAPON, act_once_per_press=True)
    def _previous_weapon(self) -> None:
        self._cycle_weapon(-1)

    @on_key_press(ActionKeys.SWITCH_THRUSTER, act_once_per_press=True)
    def _switch_thruster(self) -> None:
        self._curr_thruster_index = (self._curr_thruster_index + 1) % len(self._thrusters)
        self._set_thruster_theme()

    @on_key_press(MovementKeys.UP)
    def _move_up(self) -> None:
        if not self._has_fuel():
            return

        if self.velocity.y >= self._get_max_speed():
            return self.set_last_known_direction()

        accel = VectorF(0, self._get_accel())
        self._curr_acceleration = accel
        self.velocity += accel
        self.set_last_known_direction()

    @on_key_press(MovementKeys.DOWN)
    def _move_down(self) -> None:
        if not self._has_fuel():
            return

        if self.velocity.y <= -self._get_max_speed():
            return self.set_last_known_direction()

        accel = VectorF(0, -self._get_accel())
        self._curr_acceleration = accel
        self.velocity += accel
        self.set_last_known_direction()

    @on_key_press(MovementKeys.LEFT)
    def _move_left(self) -> None:
        if not self._has_fuel():
            return

        if self.velocity.x <= -self._get_max_speed():
            return self.set_last_known_direction()

        accel = VectorF(-self._get_accel(), 0)
        self._curr_acceleration = accel
        self.velocity += accel
        self.set_last_known_direction()

    @on_key_press(MovementKeys.RIGHT)
    def _move_right(self) -> None:
        if not self._has_fuel():
            return

        if self.velocity.x >= self._get_max_speed():
            return self.set_last_known_direction()

        accel = VectorF(self._get_accel(), 0)
        self._curr_acceleration = accel
        self.velocity += accel
        self.set_last_known_direction()

    ################
    """ CHEATS!! """
    ################

    @on_key_press(CheatKeys.KILL_MONSTERS)
    def _kill_all_monsters(self) -> None:
        for e in self._engine.scenario.enemies:
            e.die()
