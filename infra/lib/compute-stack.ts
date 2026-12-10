import * as fs from 'fs';
import * as path from 'path';
import * as cdk from 'aws-cdk-lib';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as ecr from 'aws-cdk-lib/aws-ecr';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as route53 from 'aws-cdk-lib/aws-route53';
import * as s3 from 'aws-cdk-lib/aws-s3';
import * as secretsmanager from 'aws-cdk-lib/aws-secretsmanager';
import { Construct } from 'constructs';

export interface ComputeStackProps extends cdk.StackProps {
  readonly domainName: string;
  readonly cloudfrontPrefixListId: string;
  readonly hostedZone: route53.IHostedZone;
  readonly backupsBucket: s3.IBucket;
  readonly mediaBucket: s3.IBucket;
  readonly webRepository: ecr.IRepository;
  readonly originSecret: secretsmanager.ISecret;
  readonly dbRootSecret: secretsmanager.ISecret;
  readonly dbWebSecret: secretsmanager.ISecret;
  readonly dbCrawlerSecret: secretsmanager.ISecret;
}

export class ComputeStack extends cdk.Stack {
  public readonly instanceRole: iam.Role;
  public readonly originDomainName: string;
  public readonly instanceId: string;

  public override get availabilityZones(): string[] {
    return [`${this.region}a`, `${this.region}b`];
  }

  constructor(scope: Construct, id: string, props: ComputeStackProps) {
    super(scope, id, props);

    this.originDomainName = `origin.${props.domainName}`;

    const region = props.env?.region ?? 'eu-central-1';

    // Public-only VPC with zero NAT Gateways to keep hobby baseline costs low.
    // Explicit AZs avoid account-specific cdk.context.json lookups in this public repo.
    const vpc = new ec2.Vpc(this, 'Vpc', {
      availabilityZones: [`${region}a`, `${region}b`],
      natGateways: 0,
      subnetConfiguration: [
        {
          name: 'Public',
          subnetType: ec2.SubnetType.PUBLIC,
          cidrMask: 24,
        },
      ],
    });

    const securityGroup = new ec2.SecurityGroup(this, 'OriginSecurityGroup', {
      vpc,
      description: 'Allow HTTPS (443) only from AWS CloudFront origin-facing prefix list; no SSH',
      allowAllOutbound: true,
    });

    // Only CloudFront edge nodes can reach port 443; port 22 and port 80 remain closed.
    securityGroup.addIngressRule(
      ec2.Peer.prefixList(props.cloudfrontPrefixListId),
      ec2.Port.tcp(443),
      'HTTPS from CloudFront origin-facing prefix list',
    );

    this.instanceRole = new iam.Role(this, 'Ec2InstanceRole', {
      assumedBy: new iam.ServicePrincipal('ec2.amazonaws.com'),
      description: 'Least-privilege IAM role for Harta Politicii EC2 host (SSM, ECR, S3, DNS-01)',
      managedPolicies: [
        iam.ManagedPolicy.fromAwsManagedPolicyName('AmazonSSMManagedInstanceCore'),
      ],
    });

    // Pull immutable PHP 5.6 prod images from private ECR.
    props.webRepository.grantPull(this.instanceRole);

    // Backups bucket: PutObject ONLY (no DeleteObject / DeleteObjectVersion).
    this.instanceRole.addToPolicy(
      new iam.PolicyStatement({
        sid: 'PutBackupsOnly',
        effect: iam.Effect.ALLOW,
        actions: ['s3:PutObject'],
        resources: [props.backupsBucket.arnForObjects('*')],
      }),
    );

    // Media bucket: sync people photos to/from EC2 data volume.
    props.mediaBucket.grantReadWrite(this.instanceRole);

    // Read auto-generated DB & origin secrets via IMDSv2 on the host.
    props.originSecret.grantRead(this.instanceRole);
    props.dbRootSecret.grantRead(this.instanceRole);
    props.dbWebSecret.grantRead(this.instanceRole);
    props.dbCrawlerSecret.grantRead(this.instanceRole);

    // Read CloudFront distribution ID from SSM Parameter Store (populated by EdgeStack).
    this.instanceRole.addToPolicy(
      new iam.PolicyStatement({
        sid: 'ReadAppSsmParams',
        effect: iam.Effect.ALLOW,
        actions: ['ssm:GetParameter'],
        resources: [
          cdk.Stack.of(this).formatArn({
            service: 'ssm',
            resource: 'parameter',
            resourceName: 'hartapoliticii/*',
          }),
        ],
      }),
    );

    // Strictly scoped Route 53 DNS-01 permission for origin cert renewal ONLY.
    this.instanceRole.addToPolicy(
      new iam.PolicyStatement({
        sid: 'Route53Dns01AcmeChallengeOnly',
        effect: iam.Effect.ALLOW,
        actions: ['route53:ChangeResourceRecordSets'],
        resources: [props.hostedZone.hostedZoneArn],
        conditions: {
          StringEquals: {
            'route53:ChangeResourceRecordSetsNormalizedRecordNames': [
              `_acme-challenge.${this.originDomainName}`,
            ],
            'route53:ChangeResourceRecordSetsRecordTypes': ['TXT'],
          },
        },
      }),
    );

    this.instanceRole.addToPolicy(
      new iam.PolicyStatement({
        sid: 'Route53Dns01LookupAndStatus',
        effect: iam.Effect.ALLOW,
        actions: ['route53:ListHostedZones', 'route53:ListHostedZonesByName', 'route53:GetChange'],
        resources: ['*'],
      }),
    );

    const primarySubnet = vpc.publicSubnets[0];

    // Separate retained encrypted EBS volume for MariaDB data and images/people*.
    const dataVolume = new ec2.Volume(this, 'DataVolume', {
      availabilityZone: primarySubnet.availabilityZone,
      size: cdk.Size.gibibytes(30),
      volumeType: ec2.EbsDeviceVolumeType.GP3,
      encrypted: true,
      removalPolicy: cdk.RemovalPolicy.RETAIN,
    });

    const userDataTemplate = fs.readFileSync(
      path.join(__dirname, '..', 'scripts', 'user-data.sh'),
      'utf-8',
    );

    const userData = ec2.UserData.forLinux();
    // Inject only non-secret configuration values; credentials are fetched at boot via Secrets Manager.
    userData.addCommands(
      'mkdir -p /etc/hartapoliticii',
      'cat <<EOF > /etc/hartapoliticii/host.env',
      `AWS_REGION=${cdk.Aws.REGION}`,
      `DOMAIN_NAME=${props.domainName}`,
      `ORIGIN_DOMAIN=${this.originDomainName}`,
      `HOSTED_ZONE_ID=${props.hostedZone.hostedZoneId}`,
      `BACKUPS_BUCKET=${props.backupsBucket.bucketName}`,
      `MEDIA_BUCKET=${props.mediaBucket.bucketName}`,
      `ECR_REPO_URI=${props.webRepository.repositoryUri}`,
      `ORIGIN_SECRET_ARN=${props.originSecret.secretArn}`,
      `DB_ROOT_SECRET_ARN=${props.dbRootSecret.secretArn}`,
      `DB_WEB_SECRET_ARN=${props.dbWebSecret.secretArn}`,
      `DB_CRAWLER_SECRET_ARN=${props.dbCrawlerSecret.secretArn}`,
      'EOF',
      'chmod 0644 /etc/hartapoliticii/host.env',
      userDataTemplate,
    );

    const instance = new ec2.Instance(this, 'OriginInstance', {
      vpc,
      vpcSubnets: { subnets: [primarySubnet] },
      securityGroup,
      role: this.instanceRole,
      // x86_64 required because official php:5.6-apache images have no arm64 build.
      instanceType: ec2.InstanceType.of(ec2.InstanceClass.T3A, ec2.InstanceSize.SMALL),
      // Pin the public Amazon Linux 2023 (x86_64) AMI so unrelated IAM/stack updates
      // do not trigger accidental EC2 replacement when AWS publishes a newer AL2023 AMI.
      machineImage: ec2.MachineImage.genericLinux({
        [region]: 'ami-048afc2da91bc74d1',
      }),
      // Prevent surprise T3 unlimited CPU credit overage charges during crawler runs.
      creditSpecification: ec2.CpuCredits.STANDARD,
      requireImdsv2: true,
      userData,
      userDataCausesReplacement: false,
      blockDevices: [
        {
          deviceName: '/dev/xvda',
          volume: ec2.BlockDeviceVolume.ebs(20, {
            volumeType: ec2.EbsDeviceVolumeType.GP3,
            encrypted: true,
            deleteOnTermination: true,
          }),
        },
      ],
    });

    // Enforce HopLimit = 1 so host services (SSM, lego, backups) can use IMDSv2
    // while bridged Docker containers (PHP 5.6 web) cannot reach 169.254.169.254.
    const cfnInstance = instance.node.defaultChild as ec2.CfnInstance;
    cfnInstance.addPropertyOverride('MetadataOptions', {
      HttpTokens: 'required',
      HttpEndpoint: 'enabled',
      HttpPutResponseHopLimit: 1,
    });

    new ec2.CfnVolumeAttachment(this, 'DataVolumeAttachment', {
      device: '/dev/xvdf',
      instanceId: instance.instanceId,
      volumeId: dataVolume.volumeId,
    });

    const eip = new ec2.CfnEIP(this, 'OriginEip', {
      domain: 'vpc',
    });

    new ec2.CfnEIPAssociation(this, 'OriginEipAssociation', {
      allocationId: eip.attrAllocationId,
      instanceId: instance.instanceId,
    });

    new route53.ARecord(this, 'OriginDnsRecord', {
      zone: props.hostedZone,
      recordName: 'origin',
      target: route53.RecordTarget.fromIpAddresses(eip.ref),
      ttl: cdk.Duration.minutes(5),
    });

    this.instanceId = instance.instanceId;

    new cdk.CfnOutput(this, 'InstanceId', {
      value: this.instanceId,
      description: 'Connect via: aws ssm start-session --target <InstanceId>',
    });
    new cdk.CfnOutput(this, 'OriginElasticIp', {
      value: eip.ref,
    });
    new cdk.CfnOutput(this, 'DataVolumeId', {
      value: dataVolume.volumeId,
    });
  }
}
