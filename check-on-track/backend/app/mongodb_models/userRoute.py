from fastapi import APIRouter, Body
from fastapi.encoders import jsonable_encoder
from app.mongodb_models.user import MongoUser, ErrorResponseModel, ResponseModel, UserSchema, UpdateUserModel
from app.mongodb_models.mongodb import mongodb

router = APIRouter()

# 添加用户
@router.post("/", response_description="添加新用户")
def add_user(user: UserSchema = Body(...)):
    user = jsonable_encoder(user)
    new_user = mongodb.get_db()["users"].insert_one(user)
    created_user = mongodb.get_db()["users"].find_one({"_id": new_user.inserted_id})
    return ResponseModel(created_user, "用户添加成功")

# 删除用户
@router.delete("/{id}", response_description="删除用户")
def delete_user(id: str):
    delete_result = mongodb.get_db()["users"].delete_one({"_id": id})
    if delete_result.deleted_count == 1:
        return ResponseModel(id, "用户删除成功")
    return ErrorResponseModel("An error occurred", 404, "用户未找到")

# 获取单个用户
@router.get("/{id}", response_description="获取单个用户")
def retrieve_user(id: str):
    user = mongodb.get_db()["users"].find_one({"_id": id})
    if user:
        return ResponseModel(user, "用户数据获取成功")
    return ErrorResponseModel("An error occurred", 404, "用户未找到")

# 获取所有用户
@router.get("/", response_description="获取所有用户")
def retrieve_users():
    users = list(mongodb.get_db()["users"].find())
    return ResponseModel(users, "用户数据获取成功")

# 更新用户
@router.put("/{id}", response_description="更新用户")
def update_user(id: str, req: UpdateUserModel = Body(...)):
    req = {k: v for k, v in req.dict().items() if v is not None}
    update_result = mongodb.get_db()["users"].update_one({"_id": id}, {"$set": req})
    if update_result.modified_count == 1:
        updated_user = mongodb.get_db()["users"].find_one({"_id": id})
        return ResponseModel(updated_user, "用户数据更新成功")
    return ErrorResponseModel("An error occurred", 404, "用户未找到")

# 导出路由
userRouter = router