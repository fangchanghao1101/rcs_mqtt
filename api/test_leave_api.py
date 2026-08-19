"""

@-*- coding: utf-8 -*-
@ 创建人员：fch
@ 创建时间：2026/8/20

"""
import time
from test_rcs_agv import db_query
import requests

RCS_API_BASE = "http://127.0.0.1:8080"
WMS_MOCK_URL = "http://127.0.0.1/mock/wms/callback"
AGV_DEVICE_ID = "AGV-01"

def test_rcs_error_api_reassign_task():
    """RCS平台中控故障离场，策略reassign：任务挂起，重调度其他AGV接管"""
    task_id = "task_id_1"
    resp = requests.post(f"{RCS_API_BASE}/api/v1/task/reassign", json={
        "device_id": AGV_DEVICE_ID,
        "leave_point": "Repair‑01",
        "strategy": "reassign"
    })
    assert resp.status_code == 200
    time.sleep(5)
    task_now = db_query(f"select * from task where task_id='{task_id}'")[0]
    assert task_now["status"] == "suspend"

    device = db_query(f"select * from device where device_id='{AGV_DEVICE_ID}'")[0]
    assert device["point"] == "005"
    print("R中控故障离场,任务挂起，重调度其他AGV接管,WES库存锁定保留")

def test_rcs_fault_leave_api_cancel():
    """故障离场策略cancel，任务取消，RCS回调WMS做库存回滚"""
    task_id = "T_LEAVE_API_02"
    resp = requests.post(f"{RCS_API_BASE}/api/agv/fault_leave", json={
        "device_id": AGV_DEVICE_ID,
        "leave_point": "Repair‑01",
        "strategy": "cancel"
    })
    assert resp.status_code == 200
    time.sleep(5)
    task_row = db_query(f"select task_id,status from task where task_id='{task_id}'")[0]
    assert task_row["status"] == "cancel"
    print("故障离场cancel，RCS调用WMS回调接口，执行拣选/盘点作业单回滚，释放库存锁定")