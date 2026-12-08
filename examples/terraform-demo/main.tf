# Demo Terraform project for the AWS DevOps Agent.
#
# It is wasteful and insecure on purpose, so the agent has something to find:
# oversized instances, gp2 volumes, SSH open to the world, an unencrypted
# database with a hardcoded password, a bucket without encryption or versioning.
#
# DO NOT apply this to a real account. It is meant to be validated and planned
# (ideally against the local emulator: see README.md in this folder).

terraform {
  required_version = ">= 1.5"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

provider "aws" {
  region = var.region
}

variable "region" {
  description = "AWS region"
  type        = string
  default     = "us-east-1"
}

variable "ami_id" {
  description = "AMI for the demo instances"
  type        = string
  default     = "ami-12345678"
}

resource "aws_vpc" "main" {
  cidr_block = "10.0.0.0/16"

  tags = {
    Name = "demo-vpc"
  }
}

resource "aws_subnet" "public_a" {
  vpc_id                  = aws_vpc.main.id
  cidr_block              = "10.0.1.0/24"
  availability_zone       = "${var.region}a"
  map_public_ip_on_launch = true
}

resource "aws_subnet" "public_b" {
  vpc_id                  = aws_vpc.main.id
  cidr_block              = "10.0.2.0/24"
  availability_zone       = "${var.region}b"
  map_public_ip_on_launch = true
}

# Finding: SSH and the database port open to the internet
resource "aws_security_group" "web" {
  name        = "demo-web"
  description = "Web tier"
  vpc_id      = aws_vpc.main.id

  ingress {
    description = "SSH from anywhere"
    from_port   = 22
    to_port     = 22
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  ingress {
    description = "MySQL from anywhere"
    from_port   = 3306
    to_port     = 3306
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

# Finding: three m5.2xlarge for a small web tier, gp2 root volumes, no encryption
resource "aws_instance" "web" {
  count                  = 3
  ami                    = var.ami_id
  instance_type          = "m5.2xlarge"
  subnet_id              = aws_subnet.public_a.id
  vpc_security_group_ids = [aws_security_group.web.id]

  root_block_device {
    volume_type = "gp2"
    volume_size = 200
    encrypted   = false
  }

  tags = {
    Name = "demo-web-${count.index}"
  }
}

# Finding: a large unattached gp2 data volume
resource "aws_ebs_volume" "data" {
  availability_zone = "${var.region}a"
  size              = 500
  type              = "gp2"
  encrypted         = false
}

resource "aws_db_subnet_group" "main" {
  name       = "demo-db"
  subnet_ids = [aws_subnet.public_a.id, aws_subnet.public_b.id]
}

# Finding: public, unencrypted, single-AZ, no backups, hardcoded password
resource "aws_db_instance" "main" {
  identifier              = "demo-db"
  engine                  = "mysql"
  engine_version          = "8.0"
  instance_class          = "db.m5.xlarge"
  allocated_storage       = 200
  storage_type            = "gp2"
  storage_encrypted       = false
  username                = "admin"
  password                = "changeme123" # demo only: never hardcode credentials
  publicly_accessible     = true
  multi_az                = false
  backup_retention_period = 0
  skip_final_snapshot     = true
  db_subnet_group_name    = aws_db_subnet_group.main.name
  vpc_security_group_ids  = [aws_security_group.web.id]
}

# Finding: no encryption, no versioning, no public access block
resource "aws_s3_bucket" "assets" {
  bucket = "devops-agent-demo-assets-example"
}

output "web_instance_ids" {
  value = aws_instance.web[*].id
}
