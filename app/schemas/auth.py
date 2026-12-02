from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1)


class RegisterRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8)

    model_config = ConfigDict(extra="forbid")

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized or len(normalized) > 100:
            raise ValueError("name must contain 1 to 100 non-whitespace characters")
        return normalized

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("password")
    @classmethod
    def validate_password_bytes(cls, value: str) -> str:
        try:
            password_bytes = value.encode("utf-8")
        except UnicodeEncodeError as error:
            raise ValueError("password must be valid UTF-8") from error
        if len(password_bytes) > 72:
            raise ValueError("password must be at most 72 UTF-8 bytes")
        return value

    @model_validator(mode="after")
    def password_must_differ_from_email(self) -> "RegisterRequest":
        if self.password.casefold() == str(self.email).casefold():
            raise ValueError("password must not equal email")
        return self


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
