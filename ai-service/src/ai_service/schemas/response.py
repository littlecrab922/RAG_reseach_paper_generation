from pydantic import BaseModel


class ApiResponse[DataT](BaseModel):
    success: bool = True
    data: DataT

