from uuid import uuid4

TAKE_SCAN = "take_scan"
INTAKE_SCAN = "intake_scan"
SCAN_REQUIRED = "Сначала отсканируйте метку этого предмета."


def remember_take_scan(session, instance):
    session[TAKE_SCAN] = {
        "instance_id": instance.pk, "key": str(uuid4()), "position_version": instance.position_version,
    }


def clear_pending_scans(session):
    session.pop(TAKE_SCAN, None)
    session.pop(INTAKE_SCAN, None)


def take_key_for(session, instance):
    scan = session.get(TAKE_SCAN)
    if scan and scan["instance_id"] == instance.pk:
        return scan["key"]
    return None
