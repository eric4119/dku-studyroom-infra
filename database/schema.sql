/*M!999999\- enable the sandbox mode */ 

/*!40101 SET @OLD_CHARACTER_SET_CLIENT=@@CHARACTER_SET_CLIENT */;
/*!40101 SET @OLD_CHARACTER_SET_RESULTS=@@CHARACTER_SET_RESULTS */;
/*!40101 SET @OLD_COLLATION_CONNECTION=@@COLLATION_CONNECTION */;
/*!40101 SET NAMES utf8mb4 */;
/*!40103 SET @OLD_TIME_ZONE=@@TIME_ZONE */;
/*!40103 SET TIME_ZONE='+00:00' */;
/*!40014 SET @OLD_UNIQUE_CHECKS=@@UNIQUE_CHECKS, UNIQUE_CHECKS=0 */;
/*!40014 SET @OLD_FOREIGN_KEY_CHECKS=@@FOREIGN_KEY_CHECKS, FOREIGN_KEY_CHECKS=0 */;
/*!40101 SET @OLD_SQL_MODE=@@SQL_MODE, SQL_MODE='NO_AUTO_VALUE_ON_ZERO' */;
/*!40111 SET @OLD_SQL_NOTES=@@SQL_NOTES, SQL_NOTES=0 */;
DROP TABLE IF EXISTS `reservation_slots`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `reservation_slots` (
  `room_id` varchar(24) NOT NULL,
  `booking_date` date NOT NULL,
  `slot_number` tinyint(3) unsigned NOT NULL,
  `reservation_id` bigint(20) unsigned NOT NULL,
  PRIMARY KEY (`room_id`,`booking_date`,`slot_number`),
  KEY `reservation_id` (`reservation_id`,`room_id`,`booking_date`),
  CONSTRAINT `reservation_slots_ibfk_1` FOREIGN KEY (`reservation_id`, `room_id`, `booking_date`) REFERENCES `reservations` (`id`, `room_id`, `booking_date`) ON DELETE CASCADE,
  CONSTRAINT `CONSTRAINT_1` CHECK (`slot_number` < 26)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `reservations`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `reservations` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `student_id` varchar(32) NOT NULL,
  `room_id` varchar(24) NOT NULL,
  `booking_date` date NOT NULL,
  `start_slot` tinyint(3) unsigned NOT NULL,
  `end_slot` tinyint(3) unsigned NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `one_booking_per_day` (`student_id`,`booking_date`),
  UNIQUE KEY `reservation_room_date` (`id`,`room_id`,`booking_date`),
  KEY `idx_reservations_date_room_start` (`booking_date`,`room_id`,`start_slot`),
  CONSTRAINT `CONSTRAINT_1` CHECK (`start_slot` < `end_slot` and `end_slot` <= 26 and `end_slot` - `start_slot` <= 6)
) ENGINE=InnoDB AUTO_INCREMENT=7 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40103 SET TIME_ZONE=@OLD_TIME_ZONE */;

/*!40101 SET SQL_MODE=@OLD_SQL_MODE */;
/*!40014 SET FOREIGN_KEY_CHECKS=@OLD_FOREIGN_KEY_CHECKS */;
/*!40014 SET UNIQUE_CHECKS=@OLD_UNIQUE_CHECKS */;
/*!40101 SET CHARACTER_SET_CLIENT=@OLD_CHARACTER_SET_CLIENT */;
/*!40101 SET CHARACTER_SET_RESULTS=@OLD_CHARACTER_SET_RESULTS */;
/*!40101 SET COLLATION_CONNECTION=@OLD_COLLATION_CONNECTION */;
/*!40111 SET SQL_NOTES=@OLD_SQL_NOTES */;

