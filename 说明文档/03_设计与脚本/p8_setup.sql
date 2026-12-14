SET NAMES utf8mb4;
CREATE DATABASE IF NOT EXISTS air_quality_ml DEFAULT CHARACTER SET utf8mb4;
USE air_quality_ml;
CREATE TABLE IF NOT EXISTS ml_model_version (
  model_version VARCHAR(64) NOT NULL,
  dataset_id VARCHAR(64) NOT NULL,
  algorithm VARCHAR(32) NOT NULL,
  n_clusters INT NOT NULL,
  features VARCHAR(255) NOT NULL,
  transform VARCHAR(128) NOT NULL,
  n_model_rows INT NOT NULL,
  dropped_rows INT NOT NULL,
  silhouette DOUBLE,
  ari_mean DOUBLE,
  metrics_json JSON,
  created_at DATETIME,
  PRIMARY KEY (model_version)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS ml_cluster_center (
  model_version VARCHAR(64) NOT NULL,
  cluster_id INT NOT NULL,
  cluster_name VARCHAR(64) NOT NULL,
  pm25 DECIMAL(12,4), pm10 DECIMAL(12,4), so2 DECIMAL(12,4),
  no2 DECIMAL(12,4), o3 DECIMAL(12,4), co DECIMAL(12,4),
  samples INT, aqi_mean DECIMAL(12,4),
  PRIMARY KEY (model_version, cluster_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS ml_cluster_label (
  model_version VARCHAR(64) NOT NULL,
  city_code VARCHAR(16) NOT NULL,
  observation_time DATETIME NOT NULL,
  cluster_id INT NOT NULL,
  cluster_name VARCHAR(64) NOT NULL,
  PRIMARY KEY (model_version, city_code, observation_time),
  KEY idx_time (observation_time),
  KEY idx_cluster (cluster_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
DELETE FROM ml_cluster_label WHERE model_version='aq_kmeans_v1';
DELETE FROM ml_cluster_center WHERE model_version='aq_kmeans_v1';
DELETE FROM ml_model_version WHERE model_version='aq_kmeans_v1';
INSERT INTO ml_model_version VALUES ('aq_kmeans_v1','air_quality_core_v2','KMeans',4,'pm25,pm10,so2,no2,o3,co','log1p + StandardScaler',47766,129,0.218700,0.976900,'{"silhouette_by_k": {"2": 0.3018, "3": 0.2253, "4": 0.2187, "5": 0.1874, "6": 0.1855}, "ari_mean_by_k": {"2": 0.9964, "3": 0.9931, "4": 0.9769, "5": 0.9576, "6": 0.9633}, "cluster_sizes": {"0": 14549, "1": 7376, "2": 10704, "3": 15137}, "cluster_names": {"0": "中浓度·O₃主导型", "1": "高浓度·CO主导型", "2": "中浓度·NO₂主导型", "3": "低浓度·O₃主导型"}, "seeds": [2026, 1, 7]}',NOW());
INSERT INTO ml_cluster_center VALUES ('aq_kmeans_v1',0,'中浓度·O₃主导型',28.2800,54.3500,8.1900,19.3100,71.2400,0.5900,14549,55.8200);
INSERT INTO ml_cluster_center VALUES ('aq_kmeans_v1',1,'高浓度·CO主导型',59.3000,95.7400,10.1900,44.3300,24.1300,1.0400,7376,93.2600);
INSERT INTO ml_cluster_center VALUES ('aq_kmeans_v1',2,'中浓度·NO₂主导型',28.7500,52.1800,5.8500,32.6700,22.1200,0.6400,10704,53.9500);
INSERT INTO ml_cluster_center VALUES ('aq_kmeans_v1',3,'低浓度·O₃主导型',8.5200,20.4200,5.7700,10.8800,57.2100,0.4400,15137,25.7000);