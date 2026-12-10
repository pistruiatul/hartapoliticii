import * as cdk from 'aws-cdk-lib';
import * as ecr from 'aws-cdk-lib/aws-ecr';
import * as s3 from 'aws-cdk-lib/aws-s3';
import * as secretsmanager from 'aws-cdk-lib/aws-secretsmanager';
import { Construct } from 'constructs';

export class StorageStack extends cdk.Stack {
  public readonly backupsBucket: s3.Bucket;
  public readonly mediaBucket: s3.Bucket;
  public readonly logsBucket: s3.Bucket;
  public readonly webRepository: ecr.Repository;
  public readonly ingestApiRepository: ecr.Repository;
  public readonly crawlerRepository: ecr.Repository;
  public readonly originSecret: secretsmanager.Secret;
  public readonly dbRootSecret: secretsmanager.Secret;
  public readonly dbWebSecret: secretsmanager.Secret;
  public readonly dbCrawlerSecret: secretsmanager.Secret;

  constructor(scope: Construct, id: string, props?: cdk.StackProps) {
    super(scope, id, props);

    // Nightly gzipped MariaDB dumps. Object Lock + Versioning + PutObject-only EC2 IAM
    // prevents a compromised host from deleting backups.
    this.backupsBucket = new s3.Bucket(this, 'BackupsBucket', {
      encryption: s3.BucketEncryption.S3_MANAGED,
      enforceSSL: true,
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      versioned: true,
      objectLockEnabled: true,
      objectLockDefaultRetention: s3.ObjectLockRetention.governance(cdk.Duration.days(14)),
      lifecycleRules: [
        {
          id: 'ExpireOldBackups',
          expiration: cdk.Duration.days(45),
          noncurrentVersionExpiration: cdk.Duration.days(30),
          abortIncompleteMultipartUploadAfter: cdk.Duration.days(7),
        },
      ],
      removalPolicy: cdk.RemovalPolicy.RETAIN,
    });

    // Politician photos (images/people, images/people_medium, images/people_tiny) backup/sync.
    this.mediaBucket = new s3.Bucket(this, 'MediaBucket', {
      encryption: s3.BucketEncryption.S3_MANAGED,
      enforceSSL: true,
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      versioned: true,
      lifecycleRules: [
        {
          id: 'AbortIncompleteUploads',
          abortIncompleteMultipartUploadAfter: cdk.Duration.days(7),
        },
      ],
      removalPolicy: cdk.RemovalPolicy.RETAIN,
    });

    // CloudFront Standard Logging v1 requires BUCKET_OWNER_PREFERRED + S3_MANAGED encryption.
    this.logsBucket = new s3.Bucket(this, 'LogsBucket', {
      encryption: s3.BucketEncryption.S3_MANAGED,
      enforceSSL: true,
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      objectOwnership: s3.ObjectOwnership.BUCKET_OWNER_PREFERRED,
      lifecycleRules: [
        {
          id: 'ExpireAccessLogs',
          expiration: cdk.Duration.days(30),
          abortIncompleteMultipartUploadAfter: cdk.Duration.days(7),
        },
      ],
      removalPolicy: cdk.RemovalPolicy.RETAIN,
    });

    // Private ECR repository for the hardened linux/amd64 PHP 5.6 production image.
    this.webRepository = new ecr.Repository(this, 'WebRepository', {
      repositoryName: 'hartapoliticii-web',
      encryption: ecr.RepositoryEncryption.AES_256,
      imageScanOnPush: true,
      lifecycleRules: [
        {
          description: 'Keep last 5 web images',
          maxImageCount: 5,
        },
      ],
      removalPolicy: cdk.RemovalPolicy.RETAIN,
    });

    // Private ECR repository for the internal Python 3 Ingest API (DB boundary).
    this.ingestApiRepository = new ecr.Repository(this, 'IngestApiRepository', {
      repositoryName: 'hartapoliticii-ingest-api',
      encryption: ecr.RepositoryEncryption.AES_256,
      imageScanOnPush: true,
      lifecycleRules: [
        {
          description: 'Keep last 5 ingest-api images',
          maxImageCount: 5,
        },
      ],
      removalPolicy: cdk.RemovalPolicy.RETAIN,
    });

    // Private ECR repository for standalone Python 3 scrapers (zero DB credentials).
    this.crawlerRepository = new ecr.Repository(this, 'CrawlerRepository', {
      repositoryName: 'hartapoliticii-crawler',
      encryption: ecr.RepositoryEncryption.AES_256,
      imageScanOnPush: true,
      lifecycleRules: [
        {
          description: 'Keep last 5 crawler images',
          maxImageCount: 5,
        },
      ],
      removalPolicy: cdk.RemovalPolicy.RETAIN,
    });

    // Auto-generated secrets (alphanumeric only so shell env, Caddyfile, and SQL GRANT stay clean).
    const secretGen: secretsmanager.SecretStringGenerator = {
      passwordLength: 40,
      excludePunctuation: true,
      includeSpace: false,
    };

    this.originSecret = new secretsmanager.Secret(this, 'OriginSecret', {
      description: 'Shared X-Origin-Secret header verified by Caddy on origin.hartapoliticii.ro',
      generateSecretString: secretGen,
    });

    this.dbRootSecret = new secretsmanager.Secret(this, 'DbRootSecret', {
      description: 'MariaDB root password for Harta Politicii',
      generateSecretString: secretGen,
    });

    this.dbWebSecret = new secretsmanager.Secret(this, 'DbWebSecret', {
      description: 'MariaDB read-only hp_web password for Harta Politicii web container',
      generateSecretString: secretGen,
    });

    this.dbCrawlerSecret = new secretsmanager.Secret(this, 'DbCrawlerSecret', {
      description: 'MariaDB read/write hp_crawler password for Harta Politicii crawlers',
      generateSecretString: secretGen,
    });

    new cdk.CfnOutput(this, 'BackupsBucketName', {
      value: this.backupsBucket.bucketName,
    });
    new cdk.CfnOutput(this, 'MediaBucketName', {
      value: this.mediaBucket.bucketName,
    });
    new cdk.CfnOutput(this, 'LogsBucketName', {
      value: this.logsBucket.bucketName,
    });
    new cdk.CfnOutput(this, 'IngestApiRepositoryUri', {
      value: this.ingestApiRepository.repositoryUri,
    });
    new cdk.CfnOutput(this, 'CrawlerRepositoryUri', {
      value: this.crawlerRepository.repositoryUri,
    });
    new cdk.CfnOutput(this, 'WebRepositoryUri', {
      value: this.webRepository.repositoryUri,
    });
  }
}
