-- Stores clean extracted plain text for ingested news articles so sentiment
-- classification and future NLP passes can be replayed without re-crawling.
CREATE TABLE IF NOT EXISTS news_article_texts (
  idarticle INT(11) NOT NULL,
  body_text MEDIUMTEXT NOT NULL,
  text_hash CHAR(64) NOT NULL,
  fetched_at INT(11) NOT NULL,
  PRIMARY KEY (idarticle)
) ENGINE=InnoDB DEFAULT CHARSET=utf8;

-- Stores per-(article, politician) favorability classifications produced by JEV.
CREATE TABLE IF NOT EXISTS news_people_sentiment (
  idarticle INT(11) NOT NULL,
  idperson INT(11) NOT NULL,
  sentiment VARCHAR(16) NOT NULL,
  confidence FLOAT NOT NULL,
  prob_favorable FLOAT NOT NULL DEFAULT 0,
  prob_neutral FLOAT NOT NULL DEFAULT 0,
  prob_unfavorable FLOAT NOT NULL DEFAULT 0,
  model VARCHAR(64) NOT NULL,
  rubric_version VARCHAR(32) NOT NULL,
  classified_at INT(11) NOT NULL,
  PRIMARY KEY (idarticle, idperson),
  KEY idx_sentiment_person (idperson, sentiment),
  KEY idx_sentiment_rubric (rubric_version)
) ENGINE=InnoDB DEFAULT CHARSET=utf8;
