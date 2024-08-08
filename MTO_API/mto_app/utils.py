from enum import IntEnum, StrEnum


class OTIFTags(IntEnum):
    OTIFNone = 0,
    OT_False_IF_False = 1,
    OT_True_IF_True = 2,
    OT_True_IF_False = 3,
    OT_False_IF_True = 4,

class DBR_Settings(StrEnum):
    delivery_tolerance = 'DeliveryTolerance',
    mfg_tolerance = 'MfgTolerance'
    