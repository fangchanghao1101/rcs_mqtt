"""

@-*- coding: utf-8 -*-
@ 创建人员：fch
@ 创建时间：2026/8/20

"""
import json
import time

import pymysql
import pytest
import paho.mqtt.client as mqtt
import yaml
import os


pro_file = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
config_file = os.path.join(pro_file, 'config', 'config.yaml')


def get_config(file):
    with open(file, 'r', encoding='utf-8') as f:
        cfg = yaml.load(f, Loader=yaml.FullLoader)
    cfg["mqtt"]["broker"] = os.getenv("MQTT_BROKER", cfg["mqtt"]["broker"])
    cfg["mqtt"]["port"] = int(os.getenv("MQTT_PORT", cfg["mqtt"]["port"]))
    cfg["mysql"]["host"] = os.getenv("MYSQL_HOST", cfg["mysql"]["host"])
    cfg["mysql"]["port"] = int(os.getenv("MYSQL_PORT", cfg["mysql"]["port"]))
    cfg["mysql"]["user"] = os.getenv("MYSQL_USER", cfg["mysql"]["user"])
    cfg["mysql"]["password"] = os.getenv("MYSQL_PASSWORD", cfg["mysql"]["password"])
    cfg["mysql"]["database"] = os.getenv("MYSQL_DB", cfg["mysql"]["database"])
    cfg["rcs_api"]["base_url"] = os.getenv("RCS_API_BASE", cfg["rcs_api"]["base_url"])
    return cfg

# MQTT Topic
TOPIC_CMD = f"rcs/cmd/{get_config(config_file)['mqtt']['device']}"
TOPIC_REPORT = f"rcs/report/{get_config(config_file)['mqtt']['device']}"
TOPIC_QUERY_STATE = f"rcs/query_state/{get_config(config_file)['mqtt']['device']}"
TOPIC_QUERY_REPLY = f"rcs/query_reply/{get_config(config_file)['mqtt']['device']}"

# 轮询配置
SCHEDULER_POLL_SEC = 10        # 调度轮询车辆状态周期
MAX_RUN_TIME = 120              # 任务最大执行时长，业务超时巡检
FAULT_LEAVE_STRATEGY = "suspend_schedule_other"  # 故障离场策略
mqtt_client: mqtt.Client = None
received_task_cmd = None
finished_task_id = None


# MQTT 回调
def on_connect(client, userdata, flags, rc):
    print("Connected with result code " + str(rc))
    client.subscribe(TOPIC_CMD)
    client.subscribe(TOPIC_QUERY_STATE)

def on_message(client, userdata, msg):
    global received_task_cmd, finished_task_id
    payload = msg.payload.decode('utf-8')
    try:
        data = json.loads(payload)
    except json.JSONDecodeError:
        print("Invalid JSON:", payload)
        return
    if msg.topic == TOPIC_CMD:
        received_task_cmd = data
    elif msg.topic == TOPIC_QUERY_STATE:
        # 轮询查询车辆状态
        if finished_task_id is not None:
            query_state = {
                "task_id": finished_task_id,
                "status": "idle",
                "device_id": get_config(config_file)['mqtt']['device']
            }
        else:
            query_state = {
                "task_id": None,
                "status": "running",
                "device_id": get_config(config_file)['mqtt']['device']
            }
        client.subscribe(TOPIC_QUERY_REPLY, json.dumps(query_state))


def db_query(sql):
    conn = pymysql.connect(
        host=get_config(config_file)['mysql']['host'],
        port=get_config(config_file)['mysql']['port'],
        user=get_config(config_file)['mysql']['user'],
        password=get_config(config_file)['mysql']['password'],
        database=get_config(config_file)['mysql']['database'],
    )
    cursor = conn.cursor(pymysql.cursors.DictCursor)
    cursor.execute(sql)
    res = cursor.fetchall()
    cursor.close()
    conn.close()
    return res


def setup_module():
    global mqtt_client
    mqtt_client = mqtt.Client(client_id=get_config(config_file)['mqtt']['client'], clean_session=True)
    mqtt_client.on_connect = on_connect
    mqtt_client.on_message = on_message
    mqtt_client.connect(get_config(config_file)['mqtt']['host'], get_config(config_file)['mqtt']['port'], 60)
    mqtt_client.loop_start()
    time.sleep(3)


# 测试
def test_agv_report_error_task():
    """车辆上报错误任务暂停等待车辆恢复"""
    global received_task_cmd
    received_task_cmd = None
    task_id = "error_001"
    wait_num = 0
    while received_task_cmd is None and wait_num < 10:
        time.sleep(SCHEDULER_POLL_SEC)
        wait_num += 1
    assert received_task_cmd is not None

    error_report = {
        "task_id": task_id,
        "status": "error",
        "device_id": get_config(config_file)['mqtt']['device'],
        "evnt": "error_report",
    }
    mqtt_client.publish(TOPIC_REPORT, json.dumps(error_report))
    print("上报车辆故障")
    time.sleep(5)

    # 查询数据库断言
    task_now = db_query(f"select * from task where task_id='{task_id}'")[0]
    device_id = db_query(f"select * from device where device_id='{get_config(config_file)['mqtt']['device']}'")[0]
    assert task_now['status'] == "stop"
    assert device_id['status'] == "error"
    print("测试通过，车辆上报故障，任务暂停")


def test_agv_leave_task():
    """
    故障离场
    策略1 suspend_schedule_other：任务挂起，调度其他AGV接管搬运
    策略2 cancel：直接取消该搬运任务，需要库存系统业务回滚
    """
    global received_task_cmd
    received_task_cmd = None
    task_id = "leave_001"
    wait_num = 0
    while received_task_cmd is None and wait_num < 10:
        time.sleep(SCHEDULER_POLL_SEC)
        wait_num += 1
    assert received_task_cmd is not None

    leave_report = {
        "task_id": task_id,
        "status": "leave",
        "device_id": get_config(config_file)['mqtt']['device'],
        "evnt": "leave_report",
        "strategy": FAULT_LEAVE_STRATEGY
    }
    mqtt_client.publish(TOPIC_REPORT, json.dumps(leave_report))
    print("上报车辆故障离场")
    time.sleep(5)
    task_now = db_query(f"select * from task where task_id='{task_id}'")[0]
    if FAULT_LEAVE_STRATEGY == "suspend_schedule_other":
        assert task_now['status'] == "suspend_reassign"
    elif FAULT_LEAVE_STRATEGY == "cancel":
        assert task_now['status'] == "cancel"
    print("测试通过，车辆故障离场")


def test_agv_task_timeout():
    """
    AGV直接断网，调度查询车辆状态轮询超时
    车辆标记offline离线，不修改task状态
    """
    global received_task_cmd
    received_task_cmd = None
    task_id = "timeout_001"
    wait_num = 0
    while received_task_cmd is None and wait_num < 10:
        time.sleep(SCHEDULER_POLL_SEC)
        wait_num += 1
    assert received_task_cmd is not None

    # 模拟车辆断网
    mqtt_client.loop_stop()
    mqtt_client.disconnect()

    time.sleep(MAX_RUN_TIME * 2)
    task = db_query(f"select * from task where task_id='{task_id}'")[0]
    device = db_query(f"select * from device where device_id='{get_config(config_file)['mqtt']['device']}'")[0]
    assert task['status'] == "running"
    assert device['status'] == "offline"

    # 任务超时巡检
    time.sleep(MAX_RUN_TIME)
    task_after = db_query(f"select * from task where task_id='{task_id}'")[0]
    assert task_after['status'] == "timeout"
    print("测试通过，车辆直接断网，任务超时")





if __name__ == '__main__':
    print(pro_file)
    print(config_file)
    print(get_config(config_file)['mqtt']['device'])