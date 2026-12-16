package models

type User struct {
	ID   uint64 `gorm:"primaryKey"`
	Data string `gorm:"type:json"`
}
