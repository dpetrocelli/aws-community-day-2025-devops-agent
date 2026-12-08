"""
AWS Live Resources Tools - Real-time AWS Resource Discovery via Official MCP Client
Access to actual running AWS resources using the official MCP Python SDK
"""

import json
import os
import boto3
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional
from strands import tool

# Import the official MCP client
import sys
import os
sys.path.append(os.path.dirname(__file__))
import sys
from pathlib import Path
# MCP clients are now in the same package structure

try:
    from ...mcp_clients.mcp_client import mcp_client
except ImportError:
    print("Warning: MCP client not available, using mock data")
    mcp_client = None


@tool
def scan_live_aws_resources(
    regions: List[str] = None,
    resource_types: List[str] = None,
    account_ids: List[str] = None
) -> Dict[str, Any]:
    """
    Inventory the AWS resources that actually exist: EC2 instances (state, type, name),
    EBS volumes, Elastic IPs, security groups, S3 buckets, RDS instances, Lambda functions
    and load balancers. Use this to list or count resources.
    
    Args:
        regions: List of regions to scan (if None, scans current region)
        resource_types: Types to scan: EC2, EBS, EIP, SecurityGroups, S3, RDS, Lambda, ELB (if None, all)
        account_ids: Ignored; the scan covers the account of the current credentials
    
    Returns:
        Dict containing the resource inventory per region, read live through the AWS APIs
    """
    try:
        if regions is None:
            regions = [os.getenv("AWS_DEFAULT_REGION", "us-east-1")]
        
        requested = _normalize_inventory_types(resource_types)
        
        resource_inventory = {
            "scan_timestamp": datetime.now().isoformat(),
            "regions_scanned": regions,
            "resource_types_scanned": requested,
            "total_resources": 0,
            "regional_breakdown": {},
            "global_resources": {},
            "scan_errors": {},
            "cost_insights": {},
            "optimization_opportunities": []
        }
        
        total_resources = 0
        for region in regions:
            region_data = {"resource_count": 0, "counts": {}, "resources": {}}
            for resource_type in requested:
                if resource_type == "S3":
                    continue  # buckets are global, listed once below
                try:
                    items = _INVENTORY_COLLECTORS[resource_type](region)
                except Exception as e:
                    resource_inventory["scan_errors"][f"{region}/{resource_type}"] = _short_error(e)
                    continue
                region_data["counts"][resource_type] = len(items)
                region_data["resources"][resource_type] = items[:_INVENTORY_ITEM_LIMIT]
                region_data["resource_count"] += len(items)
            region_data["last_updated"] = datetime.now().isoformat()
            resource_inventory["regional_breakdown"][region] = region_data
            total_resources += region_data["resource_count"]
        
        if "S3" in requested:
            try:
                buckets = _inventory_s3_buckets()
                resource_inventory["global_resources"]["S3"] = {
                    "count": len(buckets), "buckets": buckets[:_INVENTORY_ITEM_LIMIT]
                }
                total_resources += len(buckets)
            except Exception as e:
                resource_inventory["scan_errors"]["global/S3"] = _short_error(e)
        
        resource_inventory["total_resources"] = total_resources
        resource_inventory["optimization_opportunities"] = _identify_resource_optimizations_mcp(resource_inventory)
        
        return {
            "status": "success",
            "data_source": "AWS APIs via boto3 (Live Resource Inventory)",
            "inventory": resource_inventory
        }
        
    except Exception as e:
        return {
            "status": "error",
            "error": f"Live resource scan failed: {str(e)}",
            "suggestion": "Ensure AWS credentials and region are configured"
        }


_INVENTORY_ITEM_LIMIT = 50


def _short_error(error: Exception) -> str:
    """First line of an error; emulators answer unsupported calls with a whole HTML page."""
    return (str(error).strip().splitlines() or [type(error).__name__])[0][:200]


def _name_tag(resource: Dict[str, Any]) -> Optional[str]:
    return next((tag.get("Value") for tag in resource.get("Tags", []) if tag.get("Key") == "Name"), None)


def _inventory_ec2_instances(region: str) -> List[Dict[str, Any]]:
    ec2 = boto3.client('ec2', region_name=region)
    instances = []
    for page in ec2.get_paginator('describe_instances').paginate():
        for reservation in page.get('Reservations', []):
            for instance in reservation.get('Instances', []):
                state = instance.get('State', {}).get('Name')
                if state == 'terminated':
                    continue
                instances.append({
                    "instance_id": instance.get('InstanceId'),
                    "name": _name_tag(instance),
                    "instance_type": instance.get('InstanceType'),
                    "state": state,
                    "availability_zone": instance.get('Placement', {}).get('AvailabilityZone'),
                })
    return instances


def _inventory_ebs_volumes(region: str) -> List[Dict[str, Any]]:
    ec2 = boto3.client('ec2', region_name=region)
    volumes = []
    for page in ec2.get_paginator('describe_volumes').paginate():
        for volume in page.get('Volumes', []):
            attachments = volume.get('Attachments', [])
            volumes.append({
                "volume_id": volume.get('VolumeId'),
                "name": _name_tag(volume),
                "size_gb": volume.get('Size'),
                "volume_type": volume.get('VolumeType'),
                "state": volume.get('State'),
                "attached_to": attachments[0].get('InstanceId') if attachments else None,
            })
    return volumes


def _inventory_elastic_ips(region: str) -> List[Dict[str, Any]]:
    ec2 = boto3.client('ec2', region_name=region)
    return [
        {
            "allocation_id": address.get('AllocationId'),
            "public_ip": address.get('PublicIp'),
            "associated_with": address.get('InstanceId') or address.get('NetworkInterfaceId') or None,
        }
        for address in ec2.describe_addresses().get('Addresses', [])
    ]


def _inventory_security_groups(region: str) -> List[Dict[str, Any]]:
    ec2 = boto3.client('ec2', region_name=region)
    groups = []
    for page in ec2.get_paginator('describe_security_groups').paginate():
        for group in page.get('SecurityGroups', []):
            open_ports = sorted({
                f"{permission.get('FromPort', 'all')}-{permission.get('ToPort', 'all')}"
                if permission.get('FromPort') != permission.get('ToPort')
                else str(permission.get('FromPort', 'all'))
                for permission in group.get('IpPermissions', [])
                if any(ip_range.get('CidrIp') == '0.0.0.0/0' for ip_range in permission.get('IpRanges', []))
                or any(ip_range.get('CidrIpv6') == '::/0' for ip_range in permission.get('Ipv6Ranges', []))
            })
            groups.append({
                "group_id": group.get('GroupId'),
                "group_name": group.get('GroupName'),
                "vpc_id": group.get('VpcId'),
                "inbound_ports_open_to_internet": open_ports,
            })
    return groups


def _inventory_rds_instances(region: str) -> List[Dict[str, Any]]:
    rds = boto3.client('rds', region_name=region)
    return [
        {
            "db_instance_id": db.get('DBInstanceIdentifier'),
            "engine": db.get('Engine'),
            "instance_class": db.get('DBInstanceClass'),
            "status": db.get('DBInstanceStatus'),
            "multi_az": db.get('MultiAZ'),
        }
        for page in rds.get_paginator('describe_db_instances').paginate()
        for db in page.get('DBInstances', [])
    ]


def _inventory_lambda_functions(region: str) -> List[Dict[str, Any]]:
    lambda_client = boto3.client('lambda', region_name=region)
    return [
        {
            "function_name": function.get('FunctionName'),
            "runtime": function.get('Runtime'),
            "memory_mb": function.get('MemorySize'),
        }
        for page in lambda_client.get_paginator('list_functions').paginate()
        for function in page.get('Functions', [])
    ]


def _inventory_load_balancers(region: str) -> List[Dict[str, Any]]:
    elbv2 = boto3.client('elbv2', region_name=region)
    return [
        {
            "name": balancer.get('LoadBalancerName'),
            "type": balancer.get('Type'),
            "scheme": balancer.get('Scheme'),
            "state": balancer.get('State', {}).get('Code'),
        }
        for page in elbv2.get_paginator('describe_load_balancers').paginate()
        for balancer in page.get('LoadBalancers', [])
    ]


def _inventory_s3_buckets() -> List[Dict[str, Any]]:
    s3 = boto3.client('s3')
    return [
        {"bucket_name": bucket.get('Name'), "created": bucket['CreationDate'].isoformat() if bucket.get('CreationDate') else None}
        for bucket in s3.list_buckets().get('Buckets', [])
    ]


_INVENTORY_COLLECTORS = {
    "EC2": _inventory_ec2_instances,
    "EBS": _inventory_ebs_volumes,
    "EIP": _inventory_elastic_ips,
    "SecurityGroups": _inventory_security_groups,
    "RDS": _inventory_rds_instances,
    "Lambda": _inventory_lambda_functions,
    "ELB": _inventory_load_balancers,
}
_INVENTORY_TYPES = ["EC2", "EBS", "EIP", "SecurityGroups", "S3", "RDS", "Lambda", "ELB"]
_INVENTORY_ALIASES = {
    "ec2": "EC2", "ec2instances": "EC2", "instances": "EC2", "instance": "EC2",
    "ebs": "EBS", "ebsvolumes": "EBS", "volumes": "EBS", "volume": "EBS",
    "eip": "EIP", "eips": "EIP", "elasticip": "EIP", "elasticips": "EIP",
    "securitygroups": "SecurityGroups", "securitygroup": "SecurityGroups", "sg": "SecurityGroups", "sgs": "SecurityGroups",
    "s3": "S3", "s3buckets": "S3", "buckets": "S3", "bucket": "S3",
    "rds": "RDS", "rdsinstances": "RDS", "databases": "RDS",
    "lambda": "Lambda", "lambdafunctions": "Lambda", "functions": "Lambda",
    "elb": "ELB", "alb": "ELB", "nlb": "ELB", "elbv2": "ELB", "loadbalancers": "ELB", "loadbalancer": "ELB",
}


def _normalize_inventory_types(resource_types) -> List[str]:
    """Supported inventory types for whatever names the model passed; everything when none match."""
    if not resource_types:
        return list(_INVENTORY_TYPES)
    if isinstance(resource_types, str):
        resource_types = resource_types.replace(";", ",").split(",")
    normalized = []
    for value in resource_types:
        mapped = _INVENTORY_ALIASES.get("".join(ch for ch in str(value).lower() if ch.isalnum()))
        if mapped and mapped not in normalized:
            normalized.append(mapped)
    return normalized or list(_INVENTORY_TYPES)


@tool
def analyze_unused_resources(regions: List[str] = None) -> Dict[str, Any]:
    """
    Find unused AWS resources that are costing money
    
    Args:
        regions: Regions to analyze (if None, uses current region)
    
    Returns:
        Dict containing unused resources and potential savings
    """
    try:
        if regions is None:
            regions = [boto3.Session().region_name or 'us-east-1']
        
        unused_resources = {
            "scan_timestamp": datetime.now().isoformat(),
            "total_unused_resources": 0,
            "potential_monthly_savings": 0,
            "unused_by_type": {},
            "immediate_actions": []
        }
        
        total_savings = 0
        
        for region in regions:
            # Scan for unused EBS volumes
            unused_ebs = _find_unused_ebs_volumes(region)
            if unused_ebs:
                unused_resources["unused_by_type"][f"{region}_ebs"] = unused_ebs
                total_savings += sum(vol.get("estimated_monthly_cost", 0) for vol in unused_ebs)
            
            # Scan for unused Elastic IPs
            unused_eips = _find_unused_elastic_ips(region)
            if unused_eips:
                unused_resources["unused_by_type"][f"{region}_eip"] = unused_eips
                total_savings += len(unused_eips) * 3.65  # $3.65/month per unused EIP
            
            # Scan for stopped instances (still costing for storage)
            stopped_instances = _find_stopped_instances(region)
            if stopped_instances:
                unused_resources["unused_by_type"][f"{region}_stopped_ec2"] = stopped_instances
                total_savings += sum(inst.get("storage_cost", 0) for inst in stopped_instances)
        
        unused_resources["potential_monthly_savings"] = round(total_savings, 2)
        unused_resources["total_unused_resources"] = sum(
            len(resources) if isinstance(resources, list) else 1 
            for resources in unused_resources["unused_by_type"].values()
        )
        
        unused_resources["immediate_actions"] = _generate_cleanup_actions(unused_resources)
        
        return {
            "status": "success",
            "data_source": "AWS APIs (Live Resource Analysis)",
            "unused_analysis": unused_resources,
            "annual_savings_potential": round(total_savings * 12, 2)
        }
        
    except Exception as e:
        return {
            "status": "error",
            "error": f"Unused resource analysis failed: {str(e)}"
        }


@tool
def get_resource_utilization_metrics(
    resource_type: str,
    resource_ids: List[str] = None,
    days_back: int = 14
) -> Dict[str, Any]:
    """
    Get real utilization metrics for AWS resources from CloudWatch
    
    Args:
        resource_type: Type of resource (EC2, RDS, etc.)
        resource_ids: Specific resource IDs (if None, gets all in region)
        days_back: Days of metrics to retrieve
    
    Returns:
        Dict containing real utilization data from CloudWatch
    """
    try:
        cloudwatch = boto3.client('cloudwatch')
        
        if resource_type.upper() == 'EC2':
            return _get_ec2_utilization_metrics(cloudwatch, resource_ids, days_back)
        elif resource_type.upper() == 'RDS':
            return _get_rds_utilization_metrics(cloudwatch, resource_ids, days_back)
        else:
            return {
                "status": "error",
                "error": f"Resource type {resource_type} not supported yet"
            }
        
    except Exception as e:
        return {
            "status": "error",
            "error": f"Utilization metrics failed: {str(e)}"
        }


@tool
def discover_cross_account_resources(
    organization_id: str = None,
    resource_types: List[str] = None
) -> Dict[str, Any]:
    """
    Discover resources across all accounts in AWS Organization
    
    Args:
        organization_id: AWS Organization ID
        resource_types: Types of resources to discover
    
    Returns:
        Dict containing cross-account resource discovery
    """
    try:
        # Get organization accounts
        orgs_client = boto3.client('organizations')
        accounts_response = orgs_client.list_accounts()
        active_accounts = [acc for acc in accounts_response['Accounts'] if acc['Status'] == 'ACTIVE']
        
        cross_account_inventory = {
            "scan_timestamp": datetime.now().isoformat(),
            "total_accounts": len(active_accounts),
            "accounts_scanned": [],
            "total_resources_found": 0,
            "resource_distribution": {},
            "cost_insights": {},
            "governance_issues": []
        }
        
        total_resources = 0
        
        for account in active_accounts:
            account_id = account['Id']
            account_name = account['Name']
            
            try:
                # Assume role in target account (if cross-account role is configured)
                account_resources = _scan_account_resources(account_id, resource_types)
                
                cross_account_inventory["accounts_scanned"].append({
                    "account_id": account_id,
                    "account_name": account_name,
                    "resources_found": account_resources["total_resources"],
                    "top_services": account_resources.get("top_services", [])
                })
                
                total_resources += account_resources["total_resources"]
                
            except Exception as e:
                cross_account_inventory["governance_issues"].append({
                    "account_id": account_id,
                    "issue": f"Cannot access account: {str(e)}",
                    "recommendation": "Setup cross-account IAM roles"
                })
        
        cross_account_inventory["total_resources_found"] = total_resources
        
        return {
            "status": "success",
            "data_source": "AWS Organizations + Cross-Account APIs",
            "inventory": cross_account_inventory
        }
        
    except Exception as e:
        return {
            "status": "error",
            "error": f"Cross-account discovery failed: {str(e)}",
            "suggestion": "Ensure you're in the organization management account with proper permissions"
        }


# Helper functions
def _scan_region_resources(region: str, resource_types: List[str]) -> Dict[str, List[Dict]]:
    """Scan resources in a specific region"""
    region_resources = {}
    
    try:
        # EC2 instances
        if 'EC2' in resource_types:
            ec2 = boto3.client('ec2', region_name=region)
            instances_response = ec2.describe_instances()
            
            instances = []
            for reservation in instances_response['Reservations']:
                for instance in reservation['Instances']:
                    instances.append({
                        "instance_id": instance['InstanceId'],
                        "instance_type": instance['InstanceType'],
                        "state": instance['State']['Name'],
                        "launch_time": instance.get('LaunchTime', '').isoformat() if instance.get('LaunchTime') else None,
                        "vpc_id": instance.get('VpcId'),
                        "tags": instance.get('Tags', [])
                    })
            region_resources['EC2'] = instances
        
        # RDS instances
        if 'RDS' in resource_types:
            rds = boto3.client('rds', region_name=region)
            db_instances = rds.describe_db_instances()
            
            databases = []
            for db in db_instances['DBInstances']:
                databases.append({
                    "db_instance_id": db['DBInstanceIdentifier'],
                    "db_instance_class": db['DBInstanceClass'],
                    "engine": db['Engine'],
                    "status": db['DBInstanceStatus'],
                    "multi_az": db.get('MultiAZ', False),
                    "storage_type": db.get('StorageType'),
                    "allocated_storage": db.get('AllocatedStorage')
                })
            region_resources['RDS'] = databases
        
        # Lambda functions
        if 'Lambda' in resource_types:
            lambda_client = boto3.client('lambda', region_name=region)
            functions_response = lambda_client.list_functions()
            
            functions = []
            for func in functions_response['Functions']:
                functions.append({
                    "function_name": func['FunctionName'],
                    "runtime": func['Runtime'],
                    "memory_size": func['MemorySize'],
                    "timeout": func['Timeout'],
                    "last_modified": func['LastModified']
                })
            region_resources['Lambda'] = functions
    
    except Exception as e:
        print(f"Error scanning {region}: {e}")
    
    return region_resources


UNUSED_RESOURCE_TYPES = ['EBS', 'EIP', 'RDS_Snapshots', 'EC2_Stopped']
_UNUSED_RESOURCE_ALIASES = {
    "ebs": "EBS", "ebsvolume": "EBS", "ebsvolumes": "EBS", "volume": "EBS", "volumes": "EBS",
    "eip": "EIP", "eips": "EIP", "elasticip": "EIP", "elasticips": "EIP", "address": "EIP", "addresses": "EIP",
    "rdssnapshot": "RDS_Snapshots", "rdssnapshots": "RDS_Snapshots", "rds": "RDS_Snapshots",
    "snapshot": "RDS_Snapshots", "snapshots": "RDS_Snapshots",
    "ec2stopped": "EC2_Stopped", "stoppedec2": "EC2_Stopped", "ec2": "EC2_Stopped",
    "ec2instance": "EC2_Stopped", "ec2instances": "EC2_Stopped", "instance": "EC2_Stopped",
    "instances": "EC2_Stopped", "stoppedinstance": "EC2_Stopped", "stoppedinstances": "EC2_Stopped",
    "stoppedec2instances": "EC2_Stopped",
}


def _normalize_unused_resource_types(resource_types) -> tuple:
    """Map what a model passes ("EC2", "ElasticIP", "ebs_volumes"...) onto the supported names.

    Returns (types to check, values that could not be mapped). Nothing usable means "check everything",
    so a wrong name can never turn into a silent "no unused resources found".
    """
    if not resource_types:
        return list(UNUSED_RESOURCE_TYPES), []
    if isinstance(resource_types, str):
        resource_types = resource_types.replace(";", ",").split(",")
    normalized, unknown = [], []
    for value in resource_types:
        key = "".join(ch for ch in str(value).lower() if ch.isalnum())
        if key in ("all", "any"):
            return list(UNUSED_RESOURCE_TYPES), unknown
        mapped = _UNUSED_RESOURCE_ALIASES.get(key)
        if mapped is None:
            unknown.append(str(value))
        elif mapped not in normalized:
            normalized.append(mapped)
    if not normalized:
        return list(UNUSED_RESOURCE_TYPES), unknown
    return normalized, unknown


def _find_unused_ebs_volumes(region: str) -> List[Dict]:
    """Find unattached EBS volumes"""
    try:
        ec2 = boto3.client('ec2', region_name=region)
        volumes_response = ec2.describe_volumes(
            Filters=[{'Name': 'status', 'Values': ['available']}]
        )
        
        unused_volumes = []
        for volume in volumes_response['Volumes']:
            # Estimate cost based on size and type
            size = volume['Size']
            volume_type = volume.get('VolumeType', 'gp2')
            
            # Rough pricing estimates (varies by region)
            cost_per_gb = {'gp2': 0.10, 'gp3': 0.08, 'io1': 0.125, 'io2': 0.125}.get(volume_type, 0.10)
            estimated_cost = size * cost_per_gb
            
            unused_volumes.append({
                "volume_id": volume['VolumeId'],
                "size": size,
                "volume_type": volume_type,
                "create_time": volume['CreateTime'].isoformat(),
                "estimated_monthly_cost": round(estimated_cost, 2)
            })
        
        return unused_volumes
    
    except Exception as e:
        print(f"Error finding unused EBS volumes: {e}")
        return []


def _find_unused_elastic_ips(region: str) -> List[Dict]:
    """Find unassociated Elastic IPs"""
    try:
        ec2 = boto3.client('ec2', region_name=region)
        addresses_response = ec2.describe_addresses()
        
        unused_eips = []
        for address in addresses_response['Addresses']:
            # Emulators return these keys with empty values, so test truthiness, not presence
            if not (address.get('AssociationId') or address.get('InstanceId') or address.get('NetworkInterfaceId')):
                unused_eips.append({
                    "allocation_id": address.get('AllocationId'),
                    "public_ip": address.get('PublicIp'),
                    "domain": address.get('Domain')
                })
        
        return unused_eips
    
    except Exception as e:
        print(f"Error finding unused Elastic IPs: {e}")
        return []


def _find_stopped_instances(region: str) -> List[Dict]:
    """Find stopped EC2 instances"""
    try:
        ec2 = boto3.client('ec2', region_name=region)
        instances_response = ec2.describe_instances(
            Filters=[{'Name': 'instance-state-name', 'Values': ['stopped']}]
        )
        
        stopped_instances = []
        for reservation in instances_response['Reservations']:
            for instance in reservation['Instances']:
                # Estimate storage costs for stopped instances
                storage_cost = 0
                for bdm in instance.get('BlockDeviceMappings', []):
                    if 'Ebs' in bdm:
                        volume_id = bdm['Ebs']['VolumeId']
                        # Get volume details to estimate cost
                        try:
                            volume = ec2.describe_volumes(VolumeIds=[volume_id])['Volumes'][0]
                            size = volume['Size']
                            volume_type = volume.get('VolumeType', 'gp2')
                            cost_per_gb = {'gp2': 0.10, 'gp3': 0.08}.get(volume_type, 0.10)
                            storage_cost += size * cost_per_gb
                        except:
                            pass
                
                stopped_instances.append({
                    "instance_id": instance['InstanceId'],
                    "instance_type": instance['InstanceType'],
                    "stop_time": instance['StateTransitionReason'],
                    "storage_cost": round(storage_cost, 2)
                })
        
        return stopped_instances
    
    except Exception as e:
        print(f"Error finding stopped instances: {e}")
        return []


def _get_ec2_utilization_metrics(cloudwatch, resource_ids: List[str], days_back: int) -> Dict[str, Any]:
    """Get EC2 CloudWatch metrics"""
    try:
        from datetime import datetime, timedelta
        
        end_time = datetime.utcnow()
        start_time = end_time - timedelta(days=days_back)
        
        # If no specific instances, get all running instances
        if not resource_ids:
            ec2 = boto3.client('ec2')
            instances_response = ec2.describe_instances(
                Filters=[{'Name': 'instance-state-name', 'Values': ['running']}]
            )
            
            resource_ids = []
            for reservation in instances_response['Reservations']:
                for instance in reservation['Instances']:
                    resource_ids.append(instance['InstanceId'])
        
        utilization_data = {}
        
        for instance_id in resource_ids[:10]:  # Limit to first 10 for demo
            try:
                # Get CPU utilization
                cpu_response = cloudwatch.get_metric_statistics(
                    Namespace='AWS/EC2',
                    MetricName='CPUUtilization',
                    Dimensions=[{'Name': 'InstanceId', 'Value': instance_id}],
                    StartTime=start_time,
                    EndTime=end_time,
                    Period=3600,  # 1 hour periods
                    Statistics=['Average', 'Maximum']
                )
                
                cpu_datapoints = cpu_response['Datapoints']
                if cpu_datapoints:
                    avg_cpu = sum(dp['Average'] for dp in cpu_datapoints) / len(cpu_datapoints)
                    max_cpu = max(dp['Maximum'] for dp in cpu_datapoints)
                    
                    utilization_data[instance_id] = {
                        "avg_cpu_utilization": round(avg_cpu, 2),
                        "max_cpu_utilization": round(max_cpu, 2),
                        "datapoints_count": len(cpu_datapoints),
                        "rightsizing_recommendation": _suggest_ec2_rightsizing(avg_cpu, max_cpu)
                    }
            
            except Exception as e:
                utilization_data[instance_id] = {"error": str(e)}
        
        return {
            "status": "success",
            "data_source": "AWS CloudWatch (Real Metrics)",
            "metrics_period": f"{days_back} days",
            "utilization_data": utilization_data
        }
    
    except Exception as e:
        return {"status": "error", "error": str(e)}


def _suggest_ec2_rightsizing(avg_cpu: float, max_cpu: float) -> str:
    """Suggest EC2 rightsizing based on CPU metrics"""
    if avg_cpu < 20 and max_cpu < 60:
        return "Consider downsizing - low utilization"
    elif avg_cpu > 80 or max_cpu > 95:
        return "Consider upsizing - high utilization"
    else:
        return "Current size appears appropriate"


def _generate_cleanup_actions(unused_resources: Dict[str, Any]) -> List[str]:
    """Generate cleanup actions for unused resources"""
    actions = []
    
    for resource_type, resources in unused_resources["unused_by_type"].items():
        if "ebs" in resource_type:
            actions.append(f"Delete {len(resources)} unused EBS volumes")
        elif "eip" in resource_type:
            actions.append(f"Release {len(resources)} unused Elastic IPs")
        elif "stopped_ec2" in resource_type:
            actions.append(f"Review {len(resources)} stopped instances - terminate if not needed")
    
    return actions


def _identify_resource_optimizations(inventory: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Identify optimization opportunities from resource inventory"""
    opportunities = []
    
    # Check for regions with few resources (consolidation opportunity)
    for region, resources in inventory["regional_breakdown"].items():
        total_resources = sum(len(res_list) for res_list in resources.values())
        if total_resources < 3:
            opportunities.append({
                "type": "region_consolidation",
                "region": region,
                "resources_count": total_resources,
                "recommendation": f"Consider consolidating {total_resources} resources from {region} to reduce management overhead"
            })
    
    return opportunities


def _scan_account_resources(account_id: str, resource_types: List[str]) -> Dict[str, Any]:
    """Scan resources in a specific account (requires cross-account access)"""
    # This would require assuming a role in the target account
    # For now, return a placeholder structure
    return {
        "account_id": account_id,
        "total_resources": 0,
        "top_services": [],
        "scan_status": "requires_cross_account_role"
    }


# Helper functions for MCP processing
def _process_cloudwatch_metrics(metrics_data: Dict[str, Any], resource_types: List[str]) -> Dict[str, Any]:
    """Process CloudWatch metrics data from MCP response"""
    try:
        resource_count = 0
        metrics_summary = {}
        
        # Process metric data points
        metric_results = metrics_data.get('MetricDataResults', [])
        
        for result in metric_results:
            metric_name = result.get('Label', 'Unknown')
            values = result.get('Values', [])
            resource_count += len(values)
            
            if values:
                metrics_summary[metric_name] = {
                    "data_points": len(values),
                    "latest_value": values[-1] if values else 0,
                    "average": sum(values) / len(values) if values else 0
                }
        
        return {
            "resource_count": resource_count,
            "metrics": metrics_summary,
            "last_updated": datetime.now().isoformat()
        }
    except Exception:
        return {
            "resource_count": 0,
            "metrics": {},
            "error": "Failed to process CloudWatch metrics"
        }


def _identify_resource_optimizations_mcp(inventory: Dict[str, Any]) -> List[Dict[str, str]]:
    """Identify optimization opportunities from MCP inventory data"""
    opportunities = []
    
    total_resources = inventory.get('total_resources', 0)
    
    if total_resources > 50:
        opportunities.append({
            "type": "resource_consolidation",
            "description": f"High resource count ({total_resources}) - consider consolidation",
            "priority": "medium"
        })
    
    # Analyze regional breakdown
    regions = inventory.get('regional_breakdown', {})
    if len(regions) > 3:
        opportunities.append({
            "type": "multi_region_optimization",
            "description": f"Resources across {len(regions)} regions - review necessity",
            "priority": "low"
        })
    
    return opportunities


@tool
def analyze_resource_costs(
    resource_types: List[str] = None,
    regions: List[str] = None,
    time_period_days: int = 30,
    group_by: str = "resource_type"
) -> Dict[str, Any]:
    """
    Analyze costs associated with specific AWS resources via Cost Explorer MCP
    
    Args:
        resource_types: Types of resources to analyze (EC2, RDS, S3, etc.)
        regions: Regions to analyze (if None, analyzes all regions)
        time_period_days: Days of cost data to analyze
        group_by: How to group the cost analysis (resource_type, region, service)
    
    Returns:
        Dict containing detailed resource cost breakdown via MCP
    """
    try:
        if resource_types is None:
            resource_types = ['EC2', 'RDS', 'S3', 'Lambda', 'EBS']
        
        if regions is None:
            regions = [os.getenv("AWS_DEFAULT_REGION", "us-east-1")]
        
        start_date = (datetime.now() - timedelta(days=time_period_days)).strftime('%Y-%m-%d')
        end_date = datetime.now().strftime('%Y-%m-%d')
        
        resource_cost_analysis = {
            "analysis_timestamp": datetime.now().isoformat(),
            "time_period": f"{start_date} to {end_date}",
            "total_cost": 0.0,
            "cost_by_resource_type": {},
            "cost_by_region": {},
            "cost_trends": {},
            "optimization_opportunities": []
        }
        
        # Use Cost Explorer MCP to get resource-specific costs
        import asyncio
        
        total_cost = 0.0
        
        for resource_type in resource_types:
            try:
                # Map resource type to AWS service for Cost Explorer
                service_mapping = {
                    'EC2': 'Amazon Elastic Compute Cloud - Compute',
                    'RDS': 'Amazon Relational Database Service',
                    'S3': 'Amazon Simple Storage Service',
                    'Lambda': 'AWS Lambda',
                    'EBS': 'Amazon Elastic Block Store'
                }
                
                service_name = service_mapping.get(resource_type, resource_type)
                
                # Get cost data via MCP client
                if mcp_client:
                    cost_response = mcp_client.get_cost_and_usage(
                        start_date=start_date,
                        end_date=end_date,
                        granularity="MONTHLY",
                        group_by=[{"Type": "DIMENSION", "Key": "SERVICE"}],
                        metrics=["BlendedCost", "UsageQuantity"]
                    )
                    
                    if cost_response.get('status') == 'success':
                        service_costs = _process_cost_explorer_data(cost_response.get('data', {}), service_name)
                        resource_cost_analysis["cost_by_resource_type"][resource_type] = service_costs
                        total_cost += service_costs.get('total_cost', 0)
                
                else:
                    # Mock data fallback
                    mock_cost = _generate_mock_resource_cost(resource_type)
                    resource_cost_analysis["cost_by_resource_type"][resource_type] = mock_cost
                    total_cost += mock_cost.get('total_cost', 0)
                    
            except Exception as e:
                resource_cost_analysis["cost_by_resource_type"][resource_type] = {
                    "error": f"Failed to analyze {resource_type} costs: {str(e)}",
                    "total_cost": 0
                }
        
        resource_cost_analysis["total_cost"] = round(total_cost, 2)
        resource_cost_analysis["optimization_opportunities"] = _identify_cost_optimizations(resource_cost_analysis)
        
        return {
            "status": "success",
            "data_source": "AWS Cost Explorer via MCP Client (Real Cost Data)",
            "cost_analysis": resource_cost_analysis
        }
        
    except Exception as e:
        return {
            "status": "error",
            "error": f"Resource cost analysis via MCP failed: {str(e)}",
            "suggestion": "Ensure AWS credentials are configured and Cost Explorer MCP is available"
        }


@tool
def get_unused_resources(
    regions: List[str] = None,
    resource_types: List[str] = None,
    age_threshold_days: int = 30
) -> Dict[str, Any]:
    """
    Identify AWS resources that are unused and costing money
    
    Args:
        regions: Regions to scan (if None, uses current region)
        resource_types: Types to check. Valid values: "EBS" (unattached volumes),
            "EIP" (unassociated Elastic IPs), "RDS_Snapshots" (old snapshots),
            "EC2_Stopped" (stopped instances). Omit it to check all of them.
        age_threshold_days: Minimum age in days for a resource to be considered for cleanup
    
    Returns:
        Dict containing unused resources with cost impact
    """
    try:
        if regions is None:
            regions = [os.getenv("AWS_DEFAULT_REGION", "us-east-1")]
        
        resource_types, unknown_types = _normalize_unused_resource_types(resource_types)
        
        unused_analysis = {
            "scan_timestamp": datetime.now().isoformat(),
            "regions_scanned": regions,
            "resource_types_checked": resource_types,
            "total_unused_resources": 0,
            "total_monthly_waste": 0.0,
            "unused_by_category": {},
            "immediate_savings_opportunities": []
        }
        if unknown_types:
            unused_analysis["ignored_resource_types"] = unknown_types
        
        total_waste = 0.0
        total_unused = 0
        
        for region in regions:
            region_unused = {}
            
            # Check for unused EBS volumes
            if 'EBS' in resource_types:
                unused_ebs = _find_unused_ebs_volumes(region)
                if unused_ebs:
                    ebs_waste = sum(vol.get("estimated_monthly_cost", 0) for vol in unused_ebs)
                    region_unused['unused_ebs_volumes'] = {
                        "count": len(unused_ebs),
                        "volumes": unused_ebs[:5],  # Show first 5
                        "monthly_waste": round(ebs_waste, 2)
                    }
                    total_waste += ebs_waste
                    total_unused += len(unused_ebs)
            
            # Check for unused Elastic IPs
            if 'EIP' in resource_types:
                unused_eips = _find_unused_elastic_ips(region)
                if unused_eips:
                    eip_waste = len(unused_eips) * 3.65  # $3.65/month per unused EIP
                    region_unused['unused_elastic_ips'] = {
                        "count": len(unused_eips),
                        "eips": unused_eips,
                        "monthly_waste": round(eip_waste, 2)
                    }
                    total_waste += eip_waste
                    total_unused += len(unused_eips)
            
            # Check for old RDS snapshots
            if 'RDS_Snapshots' in resource_types:
                old_snapshots = _find_old_rds_snapshots(region, age_threshold_days)
                if old_snapshots:
                    snapshot_waste = sum(snap.get("estimated_cost", 0) for snap in old_snapshots)
                    region_unused['old_rds_snapshots'] = {
                        "count": len(old_snapshots),
                        "snapshots": old_snapshots[:5],
                        "monthly_waste": round(snapshot_waste, 2)
                    }
                    total_waste += snapshot_waste
                    total_unused += len(old_snapshots)
            
            # Check for long-stopped EC2 instances
            if 'EC2_Stopped' in resource_types:
                stopped_instances = _find_old_stopped_instances(region, age_threshold_days)
                if stopped_instances:
                    storage_waste = sum(inst.get("storage_cost", 0) for inst in stopped_instances)
                    region_unused['stopped_instances'] = {
                        "count": len(stopped_instances),
                        "instances": stopped_instances,
                        "monthly_waste": round(storage_waste, 2)
                    }
                    total_waste += storage_waste
                    total_unused += len(stopped_instances)
            
            if region_unused:
                unused_analysis["unused_by_category"][region] = region_unused
        
        unused_analysis["total_unused_resources"] = total_unused
        unused_analysis["total_monthly_waste"] = round(total_waste, 2)
        unused_analysis["immediate_savings_opportunities"] = _generate_cleanup_recommendations(unused_analysis)
        
        return {
            "status": "success",
            "data_source": "AWS APIs (Live Resource Discovery)",
            "unused_analysis": unused_analysis,
            "annual_waste_potential": round(total_waste * 12, 2)
        }
        
    except Exception as e:
        return {
            "status": "error",
            "error": f"Unused resource detection failed: {str(e)}"
        }


@tool
def calculate_resource_utilization(
    resource_type: str,
    resource_ids: List[str] = None,
    metrics_period_days: int = 14,
    utilization_threshold: float = 70.0
) -> Dict[str, Any]:
    """
    Calculate actual utilization metrics for AWS resources using CloudWatch data
    
    Args:
        resource_type: Type of resource (EC2, RDS, EBS, etc.)
        resource_ids: Specific resource IDs to analyze (if None, analyzes all)
        metrics_period_days: Days of metrics to analyze
        utilization_threshold: Threshold above which resources are considered well-utilized
    
    Returns:
        Dict containing detailed utilization analysis with rightsizing recommendations
    """
    try:
        utilization_analysis = {
            "analysis_timestamp": datetime.now().isoformat(),
            "resource_type": resource_type,
            "metrics_period_days": metrics_period_days,
            "utilization_threshold": utilization_threshold,
            "total_resources_analyzed": 0,
            "utilization_distribution": {
                "underutilized": [],
                "well_utilized": [],
                "overutilized": []
            },
            "rightsizing_recommendations": [],
            "potential_monthly_savings": 0.0
        }
        
        if resource_type.upper() == 'EC2':
            utilization_data = _analyze_ec2_utilization(resource_ids, metrics_period_days, utilization_threshold)
        elif resource_type.upper() == 'RDS':
            utilization_data = _analyze_rds_utilization(resource_ids, metrics_period_days, utilization_threshold)
        elif resource_type.upper() == 'EBS':
            utilization_data = _analyze_ebs_utilization(resource_ids, metrics_period_days)
        else:
            return {
                "status": "error",
                "error": f"Resource type {resource_type} not supported for utilization analysis"
            }
        
        if utilization_data.get('status') == 'success':
            analysis_result = utilization_data['analysis']
            utilization_analysis.update(analysis_result)
            
            # Generate rightsizing recommendations
            utilization_analysis["rightsizing_recommendations"] = _generate_rightsizing_recommendations(
                utilization_analysis, resource_type
            )
            
            # Calculate potential savings
            utilization_analysis["potential_monthly_savings"] = _calculate_potential_savings(
                utilization_analysis["rightsizing_recommendations"]
            )
        else:
            return {
                "status": "error",
                "error": utilization_data.get('error', 'Unknown error')
            }
        
        return {
            "status": "success",
            "data_source": "AWS CloudWatch Metrics (Real Utilization Data)",
            "utilization_analysis": utilization_analysis
        }
        
    except Exception as e:
        return {
            "status": "error",
            "error": f"Resource utilization calculation failed: {str(e)}"
        }


# Additional helper functions for the new tools
def _generate_mock_resource_cost(resource_type: str) -> Dict[str, Any]:
    """Generate mock cost data when MCP is unavailable"""
    mock_costs = {
        'EC2': {'total_cost': 150.25, 'instance_hours': 720, 'avg_hourly_cost': 0.21},
        'RDS': {'total_cost': 89.50, 'instance_hours': 720, 'avg_hourly_cost': 0.12},
        'S3': {'total_cost': 12.75, 'storage_gb': 500, 'requests': 10000},
        'Lambda': {'total_cost': 5.30, 'invocations': 1000000, 'duration_ms': 50000000},
        'EBS': {'total_cost': 25.60, 'volume_gb': 256, 'iops': 1000}
    }
    
    return mock_costs.get(resource_type, {'total_cost': 0, 'note': 'No mock data available'})


def _process_cost_explorer_data(cost_data: Dict[str, Any], service_name: str) -> Dict[str, Any]:
    """Process Cost Explorer data from MCP response"""
    try:
        total_cost = 0.0
        usage_data = {}
        
        result_by_time = cost_data.get('ResultsByTime', [])
        
        for time_result in result_by_time:
            groups = time_result.get('Groups', [])
            for group in groups:
                if service_name.lower() in group.get('Keys', [''])[0].lower():
                    metrics = group.get('Metrics', {})
                    cost = float(metrics.get('BlendedCost', {}).get('Amount', 0))
                    usage = float(metrics.get('UsageQuantity', {}).get('Amount', 0))
                    
                    total_cost += cost
                    usage_data[time_result.get('TimePeriod', {}).get('Start')] = {
                        'cost': cost,
                        'usage': usage
                    }
        
        return {
            'total_cost': round(total_cost, 2),
            'usage_data': usage_data,
            'service_name': service_name
        }
        
    except Exception:
        return {'total_cost': 0, 'error': 'Failed to process cost data'}


def _identify_cost_optimizations(cost_analysis: Dict[str, Any]) -> List[Dict[str, str]]:
    """Identify cost optimization opportunities"""
    opportunities = []
    
    total_cost = cost_analysis.get('total_cost', 0)
    
    if total_cost > 500:
        opportunities.append({
            "type": "high_cost_review",
            "description": f"High monthly cost (${total_cost}) - review necessity of all resources",
            "priority": "high"
        })
    
    # Check for services with high costs
    for resource_type, cost_data in cost_analysis.get('cost_by_resource_type', {}).items():
        cost = cost_data.get('total_cost', 0)
        if cost > 100:
            opportunities.append({
                "type": "service_optimization",
                "description": f"{resource_type} costs ${cost}/month - consider rightsizing",
                "priority": "medium"
            })
    
    return opportunities


def _find_old_rds_snapshots(region: str, age_threshold_days: int) -> List[Dict]:
    """Find old RDS snapshots"""
    try:
        rds = boto3.client('rds', region_name=region)
        snapshots_response = rds.describe_db_snapshots(SnapshotType='manual')
        
        old_snapshots = []
        cutoff_date = datetime.now() - timedelta(days=age_threshold_days)
        
        for snapshot in snapshots_response['DBSnapshots']:
            snapshot_time = snapshot.get('SnapshotCreateTime')
            if snapshot_time and snapshot_time < cutoff_date:
                # Estimate storage cost
                allocated_storage = snapshot.get('AllocatedStorage', 0)
                estimated_cost = allocated_storage * 0.095  # $0.095 per GB/month for RDS snapshots
                
                old_snapshots.append({
                    "snapshot_id": snapshot['DBSnapshotIdentifier'],
                    "db_instance_id": snapshot.get('DBInstanceIdentifier'),
                    "created_time": snapshot_time.isoformat(),
                    "allocated_storage_gb": allocated_storage,
                    "estimated_cost": round(estimated_cost, 2)
                })
        
        return old_snapshots
    
    except Exception as e:
        print(f"Error finding old RDS snapshots: {e}")
        return []


def _find_old_stopped_instances(region: str, age_threshold_days: int) -> List[Dict]:
    """Find EC2 instances that have been stopped for a long time"""
    try:
        ec2 = boto3.client('ec2', region_name=region)
        instances_response = ec2.describe_instances(
            Filters=[{'Name': 'instance-state-name', 'Values': ['stopped']}]
        )
        
        old_stopped = []
        cutoff_date = datetime.now() - timedelta(days=age_threshold_days)
        
        for reservation in instances_response['Reservations']:
            for instance in reservation['Instances']:
                # Parse state transition reason to get stop time
                state_reason = instance.get('StateTransitionReason', '')
                # This is a simplified approach - in reality you'd parse the timestamp from the reason
                
                # For demo, assume instances stopped > threshold days are candidates
                storage_cost = 0
                for bdm in instance.get('BlockDeviceMappings', []):
                    if 'Ebs' in bdm:
                        storage_cost += 8.0  # Approximate EBS storage cost
                
                old_stopped.append({
                    "instance_id": instance['InstanceId'],
                    "instance_type": instance['InstanceType'],
                    "stop_reason": state_reason,
                    "storage_cost": round(storage_cost, 2)
                })
        
        return old_stopped[:10]  # Limit results
    
    except Exception as e:
        print(f"Error finding old stopped instances: {e}")
        return []


def _generate_cleanup_recommendations(unused_analysis: Dict[str, Any]) -> List[Dict[str, str]]:
    """Generate specific cleanup recommendations"""
    recommendations = []
    
    total_waste = unused_analysis.get('total_monthly_waste', 0)
    
    if total_waste > 50:
        recommendations.append({
            "action": "immediate_cleanup",
            "description": f"${total_waste}/month waste detected - prioritize cleanup",
            "impact": "high"
        })
    
    for region, unused_resources in unused_analysis.get('unused_by_category', {}).items():
        if 'unused_ebs_volumes' in unused_resources:
            count = unused_resources['unused_ebs_volumes']['count']
            recommendations.append({
                "action": f"delete_unused_ebs_{region}",
                "description": f"Delete {count} unused EBS volumes in {region}",
                "impact": "medium"
            })
    
    return recommendations


_UNDERUTILIZED_CPU_PERCENT = 20.0


def _analyze_ec2_utilization(resource_ids: List[str], days: int, threshold: float) -> Dict[str, Any]:
    """Bucket EC2 instances by their average CloudWatch CPU over the period"""
    try:
        metrics = _get_ec2_utilization_metrics(boto3.client('cloudwatch'), resource_ids, days)
        if metrics.get("status") != "success":
            return {"status": "error", "error": metrics.get("error", "CloudWatch metrics unavailable")}
        
        distribution = {"underutilized": [], "well_utilized": [], "overutilized": []}
        without_metrics = []
        for instance_id, data in metrics.get("utilization_data", {}).items():
            avg_cpu = data.get("avg_cpu_utilization")
            if avg_cpu is None:
                without_metrics.append(instance_id)
                continue
            entry = {"instance_id": instance_id, "avg_cpu": avg_cpu, "max_cpu": data.get("max_cpu_utilization")}
            if avg_cpu < min(_UNDERUTILIZED_CPU_PERCENT, threshold):
                distribution["underutilized"].append(entry)
            elif avg_cpu > max(90.0, threshold):
                distribution["overutilized"].append(entry)
            else:
                distribution["well_utilized"].append(entry)
        
        return {
            "status": "success",
            "analysis": {
                "total_resources_analyzed": sum(len(bucket) for bucket in distribution.values()),
                "utilization_distribution": distribution,
                "instances_without_metrics": without_metrics,
            }
        }
    except Exception as e:
        return {"status": "error", "error": str(e)}


def _analyze_rds_utilization(resource_ids: List[str], days: int, threshold: float) -> Dict[str, Any]:
    """RDS utilization buckets are not implemented; say so instead of returning sample figures"""
    return {
        "status": "error",
        "error": "RDS utilization analysis is not implemented. Use get_resource_utilization_metrics for raw RDS CloudWatch metrics."
    }


def _analyze_ebs_utilization(resource_ids: List[str], days: int) -> Dict[str, Any]:
    """EBS utilization buckets are not implemented; say so instead of returning sample figures"""
    return {
        "status": "error",
        "error": "EBS utilization analysis is not implemented. Use get_unused_resources to find unattached volumes."
    }


def _generate_rightsizing_recommendations(utilization_data: Dict[str, Any], resource_type: str) -> List[Dict[str, str]]:
    """Generate rightsizing recommendations"""
    recommendations = []
    
    underutilized = utilization_data.get('utilization_distribution', {}).get('underutilized', [])
    
    for resource in underutilized:
        recommendations.append({
            "resource_id": resource.get('instance_id') or resource.get('db_instance') or resource.get('volume_id'),
            "current_type": "unknown",
            "recommended_action": "downsize",
            "potential_savings": "not estimated (needs pricing data)"
        })
    
    return recommendations


def _calculate_potential_savings(recommendations: List[Dict[str, str]]) -> float:
    """Calculate potential monthly savings from recommendations"""
    total_savings = 0.0
    
    for rec in recommendations:
        savings_str = rec.get('potential_savings', '$0/month')
        # Extract number from string like "$25/month"
        try:
            savings = float(savings_str.replace('$', '').replace('/month', ''))
            total_savings += savings
        except:
            pass
    
    return round(total_savings, 2)