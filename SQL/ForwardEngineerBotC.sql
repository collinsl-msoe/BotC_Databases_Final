-- MySQL Workbench Forward Engineering

SET @OLD_UNIQUE_CHECKS=@@UNIQUE_CHECKS, UNIQUE_CHECKS=0;
SET @OLD_FOREIGN_KEY_CHECKS=@@FOREIGN_KEY_CHECKS, FOREIGN_KEY_CHECKS=0;
SET @OLD_SQL_MODE=@@SQL_MODE, SQL_MODE='ONLY_FULL_GROUP_BY,STRICT_TRANS_TABLES,NO_ZERO_IN_DATE,NO_ZERO_DATE,ERROR_FOR_DIVISION_BY_ZERO,NO_ENGINE_SUBSTITUTION';

-- -----------------------------------------------------
-- Schema mydb
-- -----------------------------------------------------
-- -----------------------------------------------------
-- Schema botc
-- -----------------------------------------------------

-- -----------------------------------------------------
-- Schema botc
-- -----------------------------------------------------
CREATE SCHEMA IF NOT EXISTS `botc` DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci ;
USE `botc` ;

-- -----------------------------------------------------
-- Table `botc`.`roles`
-- -----------------------------------------------------
CREATE TABLE IF NOT EXISTS `botc`.`roles` (
  `role_id` INT NOT NULL AUTO_INCREMENT,
  `name` VARCHAR(100) NOT NULL,
  `team` ENUM('townsfolk', 'outsider', 'minion', 'demon', 'traveler') NOT NULL,
  `ability_text` TEXT NULL DEFAULT NULL,
  PRIMARY KEY (`role_id`),
  UNIQUE INDEX `name` (`name` ASC) VISIBLE)
ENGINE = InnoDB
DEFAULT CHARACTER SET = utf8mb4
COLLATE = utf8mb4_unicode_ci;


-- -----------------------------------------------------
-- Table `botc`.`players`
-- -----------------------------------------------------
CREATE TABLE IF NOT EXISTS `botc`.`players` (
  `player_id` INT NOT NULL AUTO_INCREMENT,
  `display_name` VARCHAR(100) NOT NULL,
  PRIMARY KEY (`player_id`))
ENGINE = InnoDB
DEFAULT CHARACTER SET = utf8mb4
COLLATE = utf8mb4_unicode_ci;


-- -----------------------------------------------------
-- Table `botc`.`games`
-- -----------------------------------------------------
CREATE TABLE IF NOT EXISTS `botc`.`games` (
  `game_id` INT NOT NULL AUTO_INCREMENT,
  `script_name` VARCHAR(100) NOT NULL,
  `storyteller_id` INT NULL DEFAULT NULL,
  `played_at` DATETIME NULL DEFAULT NULL,
  `winning_team` ENUM('good', 'evil') NULL DEFAULT NULL,
  `notes` TEXT NULL DEFAULT NULL,
  PRIMARY KEY (`game_id`),
  INDEX `fk_games_storyteller` (`storyteller_id` ASC) VISIBLE,
  CONSTRAINT `fk_games_storyteller`
    FOREIGN KEY (`storyteller_id`)
    REFERENCES `botc`.`players` (`player_id`)
    ON DELETE SET NULL)
ENGINE = InnoDB
DEFAULT CHARACTER SET = utf8mb4
COLLATE = utf8mb4_unicode_ci;


-- -----------------------------------------------------
-- Table `botc`.`game_players`
-- -----------------------------------------------------
CREATE TABLE IF NOT EXISTS `botc`.`game_players` (
  `game_player_id` INT NOT NULL AUTO_INCREMENT,
  `game_id` INT NOT NULL,
  `player_id` INT NOT NULL,
  `seat_position` INT NOT NULL,
  `starting_role_id` INT NOT NULL,
  `ending_role_id` INT NULL DEFAULT NULL,
  `alignment` ENUM('good', 'evil') NOT NULL,
  PRIMARY KEY (`game_player_id`),
  UNIQUE INDEX `uq_game_player` (`game_id` ASC, `player_id` ASC) VISIBLE,
  UNIQUE INDEX `uq_game_seat` (`game_id` ASC, `seat_position` ASC) VISIBLE,
  INDEX `fk_gp_player` (`player_id` ASC) VISIBLE,
  INDEX `fk_gp_starting_role` (`starting_role_id` ASC) VISIBLE,
  INDEX `fk_gp_ending_role` (`ending_role_id` ASC) VISIBLE,
  CONSTRAINT `fk_gp_ending_role`
    FOREIGN KEY (`ending_role_id`)
    REFERENCES `botc`.`roles` (`role_id`),
  CONSTRAINT `fk_gp_game`
    FOREIGN KEY (`game_id`)
    REFERENCES `botc`.`games` (`game_id`)
    ON DELETE CASCADE,
  CONSTRAINT `fk_gp_player`
    FOREIGN KEY (`player_id`)
    REFERENCES `botc`.`players` (`player_id`),
  CONSTRAINT `fk_gp_starting_role`
    FOREIGN KEY (`starting_role_id`)
    REFERENCES `botc`.`roles` (`role_id`))
ENGINE = InnoDB
DEFAULT CHARACTER SET = utf8mb4
COLLATE = utf8mb4_unicode_ci;


-- -----------------------------------------------------
-- Table `botc`.`rounds`
-- -----------------------------------------------------
CREATE TABLE IF NOT EXISTS `botc`.`rounds` (
  `round_id` INT NOT NULL AUTO_INCREMENT,
  `game_id` INT NOT NULL,
  `round_number` INT NOT NULL,
  `phase` ENUM('night', 'day') NOT NULL,
  PRIMARY KEY (`round_id`),
  UNIQUE INDEX `uq_round` (`game_id` ASC, `round_number` ASC, `phase` ASC) VISIBLE,
  CONSTRAINT `fk_rounds_game`
    FOREIGN KEY (`game_id`)
    REFERENCES `botc`.`games` (`game_id`)
    ON DELETE CASCADE)
ENGINE = InnoDB
DEFAULT CHARACTER SET = utf8mb4
COLLATE = utf8mb4_unicode_ci;


-- -----------------------------------------------------
-- Table `botc`.`deaths`
-- -----------------------------------------------------
CREATE TABLE IF NOT EXISTS `botc`.`deaths` (
  `death_id` INT NOT NULL AUTO_INCREMENT,
  `game_player_id` INT NOT NULL,
  `round_id` INT NOT NULL,
  `cause` ENUM('execution', 'demon', 'ability', 'other') NOT NULL,
  `notes` VARCHAR(255) NULL DEFAULT NULL,
  PRIMARY KEY (`death_id`),
  UNIQUE INDEX `game_player_id` (`game_player_id` ASC) VISIBLE,
  INDEX `fk_deaths_round` (`round_id` ASC) VISIBLE,
  CONSTRAINT `fk_deaths_gp`
    FOREIGN KEY (`game_player_id`)
    REFERENCES `botc`.`game_players` (`game_player_id`)
    ON DELETE CASCADE,
  CONSTRAINT `fk_deaths_round`
    FOREIGN KEY (`round_id`)
    REFERENCES `botc`.`rounds` (`round_id`)
    ON DELETE CASCADE)
ENGINE = InnoDB
DEFAULT CHARACTER SET = utf8mb4
COLLATE = utf8mb4_unicode_ci;


-- -----------------------------------------------------
-- Table `botc`.`round_actions`
-- -----------------------------------------------------
CREATE TABLE IF NOT EXISTS `botc`.`round_actions` (
  `action_id` INT NOT NULL AUTO_INCREMENT,
  `round_id` INT NOT NULL,
  `actor_id` INT NOT NULL,
  `role_id` INT NOT NULL,
  `target_id` INT NULL DEFAULT NULL,
  `target2_id` INT NULL DEFAULT NULL,
  `result_text` VARCHAR(255) NULL DEFAULT NULL,
  `notes` TEXT NULL DEFAULT NULL,
  PRIMARY KEY (`action_id`),
  INDEX `fk_ra_round` (`round_id` ASC) VISIBLE,
  INDEX `fk_ra_actor` (`actor_id` ASC) VISIBLE,
  INDEX `fk_ra_role` (`role_id` ASC) VISIBLE,
  INDEX `fk_ra_target` (`target_id` ASC) VISIBLE,
  INDEX `fk_ra_target2` (`target2_id` ASC) VISIBLE,
  CONSTRAINT `fk_ra_actor`
    FOREIGN KEY (`actor_id`)
    REFERENCES `botc`.`game_players` (`game_player_id`)
    ON DELETE CASCADE,
  CONSTRAINT `fk_ra_role`
    FOREIGN KEY (`role_id`)
    REFERENCES `botc`.`roles` (`role_id`),
  CONSTRAINT `fk_ra_round`
    FOREIGN KEY (`round_id`)
    REFERENCES `botc`.`rounds` (`round_id`)
    ON DELETE CASCADE,
  CONSTRAINT `fk_ra_target`
    FOREIGN KEY (`target_id`)
    REFERENCES `botc`.`game_players` (`game_player_id`)
    ON DELETE SET NULL,
  CONSTRAINT `fk_ra_target2`
    FOREIGN KEY (`target2_id`)
    REFERENCES `botc`.`game_players` (`game_player_id`)
    ON DELETE SET NULL)
ENGINE = InnoDB
DEFAULT CHARACTER SET = utf8mb4
COLLATE = utf8mb4_unicode_ci;


SET SQL_MODE=@OLD_SQL_MODE;
SET FOREIGN_KEY_CHECKS=@OLD_FOREIGN_KEY_CHECKS;
SET UNIQUE_CHECKS=@OLD_UNIQUE_CHECKS;
